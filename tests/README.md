# Independent offline validation

From the repository root, Python 3.10+:

```sh
python -m unittest discover -s tests -v
```

Tests use only Python's standard library and the local protocol module. They exercise synthetic video/audio framing, fragmented reads, EOF, invalid magic and oversized packets, plus historical timeline arithmetic. They do not start cloud resources, access game files, test live TLS endpoints or establish runtime correctness/security.

Additional validation for deployment, TLS authentication, native components, manifests and GPU interoperability is required before public release. See [audit](../docs/SECURITY_AND_REDISTRIBUTION_AUDIT.md).
