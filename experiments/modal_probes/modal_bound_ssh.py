"""OpenSSH ProxyCommand: connect through the specified Windows adapter."""
import msvcrt
import os
import socket
import struct
import sys
import threading


def main():
    index, address, host, port = sys.argv[1:]
    msvcrt.setmode(0, os.O_BINARY)
    msvcrt.setmode(1, os.O_BINARY)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
        connection.setsockopt(socket.IPPROTO_IP, 31, struct.pack("!I", int(index)))  # IP_UNICAST_IF
        connection.bind((address, 0))
        connection.settimeout(12)
        connection.connect((host, int(port)))
        connection.settimeout(None)
        connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

        def send():
            try:
                while data := os.read(0, 65536):
                    connection.sendall(data)
                connection.shutdown(socket.SHUT_WR)
            except OSError:
                try:
                    connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

        threading.Thread(target=send, daemon=True).start()
        while data := connection.recv(65536):
            while data:
                data = data[os.write(1, data):]


if __name__ == "__main__":
    main()
