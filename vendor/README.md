# vendor/

| File | Source | Verification | Use |
|---|---|---|---|
| `python-3.11.9-embed-amd64.zip` | https://www.python.org/ftp/python/3.11.9/python-3.11.9-embed-amd64.zip (the official "Windows embeddable package (64-bit)") | 2026-11-29: MD5 `6d9aa08531d48fcc261ba667e2df17c4` and size 11,249,023 bytes, identical to the record in the python.org download API. SHA-256 `009d6bf7e3b2ddca3d784fa09f90fe54336d5b60f0e0f305c37f400bf83cfd3b` (`tools/build_portable.py` checks this value) | The `python/` folder inside the portable zip; needs no installation on the target machine and writes nothing to the system |

Distributed under the Python Software Foundation licence (`LICENSE.txt` inside the package).
