/* Persistent X11 XTest input daemon for sub-millisecond key/mouse injection. */
#include <X11/Xlib.h>
#include <X11/keysym.h>
#include <X11/extensions/XTest.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(void) {
    setvbuf(stdout, NULL, _IONBF, 0);
    setvbuf(stderr, NULL, _IONBF, 0);

    Display *dpy = XOpenDisplay(NULL);
    if (!dpy) {
        fprintf(stderr, "vi_input_daemon: XOpenDisplay failed\n");
        return 1;
    }
    int ev, err, maj, min;
    if (!XTestQueryExtension(dpy, &ev, &err, &maj, &min)) {
        fprintf(stderr, "vi_input_daemon: XTestQueryExtension unavailable\n");
        XCloseDisplay(dpy);
        return 2;
    }

    unsigned char key_down[256] = {0};
    unsigned char btn_down[8] = {0};
    char line[256];

    fprintf(stdout, "INPUT_DAEMON_READY xtest=%d.%d\n", maj, min);

    while (fgets(line, sizeof(line), stdin)) {
        size_t len = strlen(line);
        while (len > 0 && (line[len - 1] == '\n' || line[len - 1] == '\r')) {
            line[--len] = '\0';
        }
        if (len == 0) continue;

        char cmd = line[0];
        if (cmd == 'R') {
            int dx = 0, dy = 0;
            if (sscanf(line + 1, "%d %d", &dx, &dy) == 2 && (dx != 0 || dy != 0)) {
                XTestFakeRelativeMotionEvent(dpy, dx, dy, CurrentTime);
                XFlush(dpy);
            }
        } else if (cmd == 'P') {
            int x = 0, y = 0, width = 0, height = 0;
            if (sscanf(line + 1, "%d %d %d %d", &x, &y, &width, &height) == 4 && width > 1 && height > 1) {
                Window window, child;
                int revert, root_x, root_y;
                XWindowAttributes attrs;
                XGetInputFocus(dpy, &window, &revert);
                if (window != None && window != PointerRoot && XGetWindowAttributes(dpy, window, &attrs) &&
                    XTranslateCoordinates(dpy, window, DefaultRootWindow(dpy), 0, 0, &root_x, &root_y, &child)) {
                    XTestFakeMotionEvent(dpy, -1, root_x + x * (attrs.width - 1) / (width - 1),
                                         root_y + y * (attrs.height - 1) / (height - 1), CurrentTime);
                    XFlush(dpy);
                }
            }
        } else if (cmd == 'M') {
            int x = 0, y = 0;
            if (sscanf(line + 1, "%d %d", &x, &y) == 2) {
                XTestFakeMotionEvent(dpy, -1, x, y, CurrentTime);
                XFlush(dpy);
            }
        } else if (cmd == 'B') {
            int down = 0, btn = 0;
            if (sscanf(line + 1, "%d %d", &down, &btn) == 2 && btn >= 1 && btn <= 7) {
                XTestFakeButtonEvent(dpy, (unsigned int)btn, down ? True : False, CurrentTime);
                btn_down[btn] = down ? 1 : 0;
                XFlush(dpy);
            }
        } else if (cmd == 'K') {
            int down = 0;
            char sym_name[128] = {0};
            if (sscanf(line + 1, "%d %127s", &down, sym_name) == 2) {
                KeySym ks = XStringToKeysym(sym_name);
                if (ks == NoSymbol && strlen(sym_name) == 1) {
                    ks = (KeySym)(unsigned char)sym_name[0];
                }
                KeyCode kc = (ks != NoSymbol) ? XKeysymToKeycode(dpy, ks) : 0;
                if (kc != 0) {
                    XTestFakeKeyEvent(dpy, kc, down ? True : False, CurrentTime);
                    key_down[kc] = down ? 1 : 0;
                    XFlush(dpy);
                }
            }
        } else if (cmd == 'U') {
            for (int kc = 0; kc < 256; kc++) {
                if (key_down[kc]) {
                    XTestFakeKeyEvent(dpy, (KeyCode)kc, False, CurrentTime);
                    key_down[kc] = 0;
                }
            }
            for (int b = 1; b <= 7; b++) {
                if (btn_down[b]) {
                    XTestFakeButtonEvent(dpy, (unsigned int)b, False, CurrentTime);
                    btn_down[b] = 0;
                }
            }
            XFlush(dpy);
        }
    }

    // Release any held keys/buttons cleanly on shutdown
    for (int kc = 0; kc < 256; kc++) {
        if (key_down[kc]) XTestFakeKeyEvent(dpy, (KeyCode)kc, False, CurrentTime);
    }
    for (int b = 1; b <= 7; b++) {
        if (btn_down[b]) XTestFakeButtonEvent(dpy, (unsigned int)b, False, CurrentTime);
    }
    XFlush(dpy);
    XCloseDisplay(dpy);
    return 0;
}
