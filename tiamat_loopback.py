"""Optional Winsock compatibility for Tiamat's isolated embedded IPv4 server."""

import struct
import subprocess

WRAPPER = r"""
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <string.h>

static BOOL local_ipv4(SOCKET s) {
    struct sockaddr_in address;
    int length = sizeof(address);
    return getsockname(s, (struct sockaddr *)&address, &length) == 0 &&
           address.sin_family == AF_INET && (ntohl(address.sin_addr.s_addr) >> 24) == 127;
}

int WSAAPI tiamat_getsockopt(SOCKET s, int level, int option, char *value, int *length) {
    int rc = getsockopt(s, level, option, value, length);
    if (rc == SOCKET_ERROR && WSAGetLastError() == WSAEOPNOTSUPP &&
        level == IPPROTO_IPV6 && option == IPV6_V6ONLY && value && length &&
        *length >= sizeof(DWORD) && local_ipv4(s)) {
        DWORD result = 1;
        memcpy(value, &result, sizeof(result));
        *length = sizeof(result);
        return 0;
    }
    return rc;
}

int WSAAPI tiamat_setsockopt(SOCKET s, int level, int option, const char *value, int length) {
    int rc = setsockopt(s, level, option, value, length);
    if (rc == SOCKET_ERROR && level == IPPROTO_IP && option == 50 && local_ipv4(s)) {
        // The release requires optional receive ECN. On local loopback
        // receive datagrams normally without attaching an ECN indication.
        return 0;
    }
    return rc;
}
"""


def stage_loopback(work):
    """Redirect the original release's Winsock imports in a separate session copy."""
    exe = work / "client.exe"
    data = bytearray(exe.read_bytes())
    pe = struct.unpack_from("<I", data, 60)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        raise ValueError("Invalid Tiamat executable")
    num_sections, = struct.unpack_from("<H", data, pe + 6)
    opt_size, = struct.unpack_from("<H", data, pe + 20)
    opt = pe + 24
    if struct.unpack_from("<H", data, opt)[0] != 0x20B:
        raise ValueError("Expected Tiamat's 64-bit PE")
    table = opt + opt_size
    sections = [struct.unpack_from("<III", data, table + i * 40 + 12) for i in range(num_sections)]

    def file_offset(rva):
        for start, size, position in sections:
            if start <= rva < start + size:
                return position + rva - start
        raise ValueError(f"RVA outside Tiamat's sections: {rva:#x}")

    def string_at(at):
        return data[at:data.index(0, at)].decode("ascii")

    imports, = struct.unpack_from("<I", data, opt + 120)
    index = file_offset(imports)
    while True:
        lookup, _, _, name, iat = struct.unpack_from("<IIIII", data, index)
        if not name:
            raise ValueError("The Tiamat PE does not import ws2_32.dll")
        offset = file_offset(name)
        if string_at(offset).lower() == "ws2_32.dll":
            break
        index += 20
    entries = []
    index = file_offset(lookup or iat)
    while value := struct.unpack_from("<Q", data, index)[0]:
        if value >> 63:
            ordinal = value & 0xffff
            function = {7: "tiamat_getsockopt", 21: "tiamat_setsockopt"}.get(ordinal, f"ws2_32.#{ordinal}")
            entries.append(f"forward_{ordinal}={function} @{ordinal} NONAME")
        else:
            name = string_at(file_offset(value) + 2)
            function = f"tiamat_{name}" if name in ("getsockopt", "setsockopt") else f"ws2_32.{name}"
            entries.append(f"{name}={function}")
        index += 8
    (work / "tcws32.def").write_text("LIBRARY tcws32\nEXPORTS\n" + "\n".join(entries) + "\n")
    (work / "tcws32.c").write_text(WRAPPER)
    subprocess.run(["x86_64-w64-mingw32-gcc", "-shared", "-O2", "-o", "tcws32.dll",
                    "tcws32.c", "tcws32.def", "-lws2_32"], cwd=work, check=True)
    data[offset:offset + 10] = b"tcws32.dll"
    trial = work / "client-loopback.exe"
    trial.write_bytes(data)
    return trial
