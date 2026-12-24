# pam_nexus.so: built by debian/rules, and by the test suite into a temporary directory.
CC ?= cc
# dpkg-buildflags arrive through the environment (debhelper exports them) and are extended here.
CFLAGS ?= -O2 -g
CPPFLAGS ?= -D_FORTIFY_SOURCE=2
CFLAGS += -fPIC -Wall -Wextra -Werror -Wformat=2 -Wshadow -fstack-protector-strong
LDFLAGS += -shared -Wl,-z,relro,-z,now -Wl,--as-needed
LDLIBS = -lpam
OUT ?= .

$(OUT)/pam_nexus.so: pam_nexus.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(LDFLAGS) -o $@ $< $(LDLIBS)

clean:
	rm -f $(OUT)/pam_nexus.so

.PHONY: clean
