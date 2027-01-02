# LocalBench — Deployment for a private academic demo

**Status (2026-11-29):** The deployment files are ready. Nothing has been published, no paid service has
been used. The Linux container was **not built and not tested**, because this machine has no Docker.

## 1. Base44 assessment

LocalBench's computational core consists of two parts: the Python server and the compiled EMBOSS 6.6.0 C
programs (which run as a separate process for each job).

* Base44's backend functions are TypeScript/JavaScript serverless scripts running on Deno
  ([documentation](https://docs.base44.com/developers/backend/resources/backend-functions/overview)).
  No way of running the Python server or the native C programs there is documented.
* Moving EMBOSS to Base44 would mean rewriting the algorithms in TypeScript. That would replace the
  validated computational engine and invalidate the 23-golden-case validation. It is against the project
  rules.
* Base44 could only be used as a "shop window" (a front end that has the computation done by a LocalBench
  API running somewhere else). But that would require writing a second copy of the existing interface and
  still a separate server.

**Recommendation:** do not use Base44; host the existing application as it is (interface + engine +
EMBOSS) in a single container. A Base44 subscription is not necessary for this project.

## 2. Options (in the recommended order)

| # | Method | Privacy | Cost | Readiness |
|---|---|---|---|---|
| A | **Portable zip** (`exports/LocalBench_portable.zip`): the lecturer runs it on their own Windows computer | Highest: no data leaves for the internet | None | Ready, tested |
| B | **Your own computer + a tunnel** (Cloudflare Tunnel or Tailscale Funnel), with `REA_DEMO_PASSWORD` | Password protected; your computer has to stay on | There are free tiers (check the current terms) | The server is ready; the tunnel setup is done with your approval |
| C | **Hugging Face Space (Docker, private)** — inside an organization, the lecturer is added as a member | Only the owner and collaborators can see it ([HF documentation](https://huggingface.co/docs/hub/en/spaces-overview)) | There is a free tier for basic CPU hardware (check the current terms) | `Dockerfile` ready, **not built** |
| D | Any container host (Render, Fly.io, Google Cloud Run…) | Password protected | Variable, most ask for payment details | `Dockerfile` ready, **not built** |

None of these will be done without your approval. Option A can be used right away.

## 3. Security measures (implemented in the code and tested)

* By default the server listens on `127.0.0.1` only.
* The `--host 0.0.0.0` option (open to the outside) **refuses to start** if the `REA_DEMO_PASSWORD`
  environment variable is absent.
* If a password is defined, every request asks for HTTP Basic authentication (the user name is free); the
  comparison is done with `hmac.compare_digest`. The password is not written to any file.
* HTTPS has to be provided by the hosting (tunnels and HF Spaces provide it automatically). Basic auth
  must not be used over plain HTTP.
* The server only answers requests that call it by a **loopback name** (`localhost`, `127.0.0.1`); if
  another name arrives in the `Host` header it returns **403** (a DNS rebinding measure). If you are
  going to use a tunnel domain, a machine name or a different published port, write those names into the
  `REA_ALLOWED_HOSTS` variable separated by commas — otherwise the demo returns 403 the first time it is
  opened. If the server binds outside loopback while that variable is empty, it prints a warning at
  startup.
* The paid API (Abliteration) is off (`config/abliteration.json`: `paid_calls_enabled: false`).
* Known limit: the demo is single-user. Everybody who knows the password sees the same job list. It is
  enough for the lecturer; it is not a multi-user service.

## 4. Steps

### A — Portable zip (recommended, immediate)

1. Send the file `exports/LocalBench_portable.zip` to the lecturer.
2. The lecturer unpacks the zip without installing anything (Python 3.11.9 comes embedded inside) and
   double-clicks `LocalBench.bat`. The details are in the `BENI_OKU.txt` file inside the zip.
3. The example data is in the `examples/` folder inside the zip (`examples/README.md`).

### B — Password-protected access from your computer

```powershell
$env:REA_DEMO_PASSWORD = "<a strong password>"
$env:REA_ALLOWED_HOSTS = "<your tunnel domain>"   # e.g. abc-def.trycloudflare.com
```

```powershell
.venv\Scripts\python.exe applications\web\server.py --host 127.0.0.1 --no-browser
```

Then expose `http://127.0.0.1:8770` over HTTPS with a tunnel tool. Installing a tunnel tool is a system
change; it is done with your approval.

**Important:** the tunnel forwards the request under its own domain. If `REA_ALLOWED_HOSTS` does not
contain that domain, the server returns 403 and the page never opens. If the domain changes with every
tunnel session (the free Cloudflare "quick tunnel"), update the variable at every start. Do not share the
tunnel domain with anyone else: as long as that name is on the allow list, the rebinding measure is
disabled for it and only the password is left.

### C/D — Container (on a machine that has Docker)

```bash
docker build -f deployment/Dockerfile --target verify -t localbench-verify .
```

This step builds EMBOSS 6.6.0 on Linux from the same official archive and runs the 23 golden cases and
the audit tests. **If it does not pass, no deployment should be made.** If it passes:

```bash
docker build -f deployment/Dockerfile -t localbench .
```

```bash
docker run -p 8770:8770 -e REA_DEMO_PASSWORD="<password>" -e REA_ALLOWED_HOSTS="localhost:8770" localbench
```

If you publish a **different port** to the outside (`-p 9000:8770`), the browser sends
`Host: localhost:9000`; since that name is not on the allow list you will get a 403. In that case pass
`REA_ALLOWED_HOSTS="localhost:9000,127.0.0.1:9000"`. For access over a domain, add that domain as well.

For a Hugging Face Space: create a **private** Docker Space under the organization, write `sdk: docker`
and `app_port: 8770` into the front matter of `README.md`, and enter the `REA_DEMO_PASSWORD` and
`REA_ALLOWED_HOSTS` (the Space's domain, `<user>-<space>.hf.space`) values in the Space's
**Secrets/Variables** section. Git LFS is required for the EMBOSS archive (118 MB).

## 5. Dependencies

| Component | Windows (local / zip) | Linux (container) |
|---|---|---|
| Python | zip: embedded CPython 3.11.9 (the python.org embeddable build); local: 3.11+, standard library only | `python:3.11-slim` |
| EMBOSS 6.6.0 | `references/emboss-6.6.0` (an MSYS2 build, with `msys-2.0.dll`) | Built from source, `/opt/emboss` (`REA_EMBOSS_PREFIX`) |
| EMBOSS data | `share/EMBOSS/data` (taxonomy and ontology excluded) | the same |
| Browser | A current Chrome/Edge/Firefox | the same |
| Resources | ~30 MB RAM (the server); an alignment job at most ~600 MB | at least 1 GB RAM recommended |
