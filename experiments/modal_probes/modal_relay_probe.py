import socket

import modal

app = modal.App("vi-cloud-relay-probe")


@app.function(timeout=30, cpu=0.125, memory=128)
def probe():
    with modal.forward(2222, unencrypted=True) as a, modal.forward(2223, unencrypted=True) as b:
        print([(host, port, socket.gethostbyname(host)) for host, port in (a.tcp_socket, b.tcp_socket)])
