/*
 * pam_nexus.so: NexusOS face unlock and Phone Key for the sign-in and lock screens.
 *
 * The module asks nexus-authd (a root daemon on a Unix socket) to authenticate the user with
 * a method they set up (face, or approval on a paired phone) and relays its progress messages
 * to the greeter. It never decides on its own and it fails safe: if the daemon is missing,
 * slow, or says anything unexpected, it returns PAM_AUTHINFO_UNAVAIL so the stack goes on to
 * the password. It never reads, stores or forwards a password.
 *
 *   auth [success=done authinfo_unavail=ignore ignore=ignore default=die] pam_nexus.so mode=lock
 *   auth [success=done authinfo_unavail=ignore ignore=ignore default=ignore] pam_nexus.so mode=login
 *
 * Options:
 *   mode=lock     non-interactive stack (kscreenlocker's kde-fingerprint), runs next to the password
 *   mode=login    sign-in screen (SDDM): only acts when the password field was left empty
 *   timeout=N     hard limit in seconds (default 75, max 300)
 *   socket=PATH   daemon socket (default /run/nexus-auth/authd.sock)
 *
 * SPDX-License-Identifier: GPL-2.0-or-later
 */
#define _GNU_SOURCE
#include <ctype.h>
#include <errno.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <syslog.h>
#include <time.h>
#include <unistd.h>

#define PAM_SM_AUTH
#include <security/pam_ext.h>
#include <security/pam_modules.h>

#define DEFAULT_SOCKET "/run/nexus-auth/authd.sock"
#define DEFAULT_TIMEOUT 75
#define MAX_TIMEOUT 300
#define LINE_MAX_LEN 4096

struct opts {
    int login;
    int timeout;
    int debug;
    const char *socket_path;
};

static void parse_opts(pam_handle_t *pamh, int argc, const char **argv, struct opts *o)
{
    o->login = 0;
    o->timeout = DEFAULT_TIMEOUT;
    o->debug = 0;
    o->socket_path = DEFAULT_SOCKET;
    for (int i = 0; i < argc; i++) {
        if (strcmp(argv[i], "mode=login") == 0)
            o->login = 1;
        else if (strcmp(argv[i], "mode=lock") == 0)
            o->login = 0;
        else if (strncmp(argv[i], "timeout=", 8) == 0) {
            int t = atoi(argv[i] + 8);
            if (t > 0)
                o->timeout = t > MAX_TIMEOUT ? MAX_TIMEOUT : t;
        } else if (strncmp(argv[i], "socket=", 7) == 0 && argv[i][7] == '/')
            o->socket_path = argv[i] + 7;
        else if (strcmp(argv[i], "debug") == 0)
            o->debug = 1;
        else
            pam_syslog(pamh, LOG_WARNING, "unknown option: %s", argv[i]);
    }
}

/* Linux user names as useradd accepts them; anything else never reaches the daemon. */
static int valid_user(const char *u)
{
    size_t n = strlen(u);
    if (n == 0 || n > 32 || !(islower((unsigned char)u[0]) || u[0] == '_'))
        return 0;
    for (size_t i = 0; i < n; i++) {
        unsigned char c = (unsigned char)u[i];
        if (!(islower(c) || isdigit(c) || c == '_' || c == '-' || c == '.' || (c == '$' && i == n - 1)))
            return 0;
    }
    return 1;
}

static int valid_service(const char *s)
{
    size_t n = strlen(s);
    if (n == 0 || n > 64)
        return 0;
    for (size_t i = 0; i < n; i++) {
        unsigned char c = (unsigned char)s[i];
        if (!(isalnum(c) || c == '-' || c == '_' || c == '.'))
            return 0;
    }
    return 1;
}

static long now_ms(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000L + ts.tv_nsec / 1000000L;
}

/* Extract a string value for "key" from one compact JSON line written by nexus-authd.
 * Handles \" \\ \/ \n \t and \uXXXX (ASCII only; other code points become '?'). */
static int json_string(const char *line, const char *key, char *out, size_t outlen)
{
    char pat[64];
    snprintf(pat, sizeof pat, "\"%s\":\"", key);
    const char *p = strstr(line, pat);
    if (!p || outlen == 0)
        return 0;
    p += strlen(pat);
    size_t o = 0;
    while (*p && *p != '"') {
        char c = *p++;
        if (c == '\\') {
            char e = *p++;
            switch (e) {
            case 'n': c = '\n'; break;
            case 't': c = '\t'; break;
            case '"': case '\\': case '/': c = e; break;
            case 'u': {
                unsigned v = 0;
                for (int i = 0; i < 4 && isxdigit((unsigned char)*p); i++, p++)
                    v = v * 16 + (unsigned)(isdigit((unsigned char)*p) ? *p - '0' : (tolower((unsigned char)*p) - 'a' + 10));
                c = (v >= 0x20 && v < 0x7f) ? (char)v : '?';
                break;
            }
            case '\0': return 0;
            default: c = '?';
            }
        }
        if ((unsigned char)c < 0x20 && c != '\n' && c != '\t')
            c = ' ';
        if (o + 1 < outlen)
            out[o++] = c;
    }
    out[o] = '\0';
    return *p == '"';
}

static void info(pam_handle_t *pamh, const char *text)
{
    if (text[0])
        pam_info(pamh, "%s", text);
}

static int connect_daemon(pam_handle_t *pamh, const struct opts *o)
{
    struct stat st;
    /* The socket must belong to root: a user can't stand up a fake daemon. */
    if (stat(o->socket_path, &st) != 0 || st.st_uid != 0 || !S_ISSOCK(st.st_mode))
        return -1;
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (fd < 0)
        return -1;
    struct sockaddr_un addr = {.sun_family = AF_UNIX};
    if (strlen(o->socket_path) >= sizeof addr.sun_path) {
        close(fd);
        return -1;
    }
    strcpy(addr.sun_path, o->socket_path);
    if (connect(fd, (struct sockaddr *)&addr, sizeof addr) != 0) {
        close(fd);
        return -1;
    }
    struct ucred cred;
    socklen_t len = sizeof cred;
    if (getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &cred, &len) != 0 || cred.uid != 0) {
        pam_syslog(pamh, LOG_ERR, "authentication daemon is not running as root; ignoring it");
        close(fd);
        return -1;
    }
    return fd;
}

static int send_all(int fd, const char *buf, size_t n)
{
    while (n > 0) {
        ssize_t w = send(fd, buf, n, MSG_NOSIGNAL);
        if (w < 0) {
            if (errno == EINTR)
                continue;
            return -1;
        }
        buf += w;
        n -= (size_t)w;
    }
    return 0;
}

static int run(pam_handle_t *pamh, const struct opts *o, const char *user, const char *service)
{
    int fd = connect_daemon(pamh, o);
    if (fd < 0) {
        if (o->debug)
            pam_syslog(pamh, LOG_DEBUG, "daemon not reachable; password only");
        return PAM_AUTHINFO_UNAVAIL;
    }
    char req[256];
    int n = snprintf(req, sizeof req, "{\"op\":\"pam\",\"user\":\"%s\",\"service\":\"%s\"}\n", user, service);
    if (n <= 0 || (size_t)n >= sizeof req || send_all(fd, req, (size_t)n) != 0) {
        close(fd);
        return PAM_AUTHINFO_UNAVAIL;
    }

    char buf[LINE_MAX_LEN + 1];
    size_t used = 0;
    long deadline = now_ms() + o->timeout * 1000L;
    int rc = PAM_AUTHINFO_UNAVAIL;
    for (;;) {
        long left = deadline - now_ms();
        if (left <= 0) {
            rc = PAM_AUTH_ERR; /* waited long enough: a plain failure, the password still works */
            break;
        }
        struct pollfd pfd = {.fd = fd, .events = POLLIN};
        int pr = poll(&pfd, 1, (int)(left > 1000 ? 1000 : left));
        if (pr < 0 && errno == EINTR)
            continue;
        if (pr < 0)
            break;
        if (pr == 0)
            continue;
        ssize_t r = recv(fd, buf + used, LINE_MAX_LEN - used, 0);
        if (r <= 0)
            break; /* daemon went away: unavailable */
        used += (size_t)r;
        buf[used] = '\0';
        char *nl;
        int finished = 0;
        while ((nl = memchr(buf, '\n', used)) != NULL) {
            *nl = '\0';
            char value[512];
            if (json_string(buf, "result", value, sizeof value)) {
                if (strcmp(value, "success") == 0)
                    rc = PAM_SUCCESS;
                else if (strcmp(value, "denied") == 0 || strcmp(value, "failed") == 0)
                    rc = PAM_AUTH_ERR;
                else
                    rc = PAM_AUTHINFO_UNAVAIL;
                finished = 1;
                char method[64];
                if (rc == PAM_SUCCESS && json_string(buf, "method", method, sizeof method))
                    pam_syslog(pamh, LOG_NOTICE, "user %s authenticated with %s", user, method);
                break;
            }
            if (json_string(buf, "info", value, sizeof value))
                info(pamh, value);
            size_t consumed = (size_t)(nl - buf) + 1;
            memmove(buf, nl + 1, used - consumed);
            used -= consumed;
        }
        if (finished)
            break;
        if (used >= LINE_MAX_LEN)
            break; /* oversized line: give up safely */
    }
    close(fd);
    return rc;
}

PAM_EXTERN int pam_sm_authenticate(pam_handle_t *pamh, int flags, int argc, const char **argv)
{
    (void)flags;
    struct opts o;
    parse_opts(pamh, argc, argv, &o);

    const char *user = NULL;
    if (pam_get_user(pamh, &user, NULL) != PAM_SUCCESS || user == NULL || !valid_user(user))
        return PAM_AUTHINFO_UNAVAIL;
    const void *svc = NULL;
    if (pam_get_item(pamh, PAM_SERVICE, &svc) != PAM_SUCCESS || svc == NULL || !valid_service(svc))
        return PAM_AUTHINFO_UNAVAIL;

    if (o.login) {
        /* Sign-in screen: the greeter answers the password prompt with what was typed. A
         * typed password is left for pam_unix; an empty one means "use face or my phone". */
        const char *tok = NULL;
        int r = pam_get_authtok(pamh, PAM_AUTHTOK, &tok, NULL);
        if (r != PAM_SUCCESS || tok == NULL)
            return PAM_AUTHINFO_UNAVAIL;
        if (tok[0] != '\0')
            return PAM_IGNORE;
        /* Don't hand an empty token on to later modules. */
        pam_set_item(pamh, PAM_AUTHTOK, NULL);
    }
    return run(pamh, &o, user, (const char *)svc);
}

PAM_EXTERN int pam_sm_setcred(pam_handle_t *pamh, int flags, int argc, const char **argv)
{
    (void)pamh;
    (void)flags;
    (void)argc;
    (void)argv;
    return PAM_IGNORE;
}
