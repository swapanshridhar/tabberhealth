# Which model the household server ran

Read directly from Ollama on that server on 6 November 2026, read-only, by the session that runs it. No host
names, addresses or keys.

    ollama version is 0.40.8
    NAME                ID              SIZE
    home-chat:latest    f184893f2cc1    15 GB

    full digest   f184893f2cc18c176576496c88275147376e639aeee84e7a6d3a8d8bae2a0b8d
    parent_model  gemma4:26b-a4b-it-qat
    model blob    sha256:4c856523d61d77922dbc0b26753a6bf6208e5d69d80db0c04dcd776832d054c5
    projector     sha256:d8e2de16e17515d9061b23c9a002715f996f9e0c87b93a9354264611bfab9239
    PARAMETER     num_ctx 16384, temperature 1, top_k 64, top_p 0.95
    Server        OLLAMA_NUM_PARALLEL=2, OLLAMA_KV_CACHE_TYPE=q8_0, OLLAMA_FLASH_ATTENTION=1
    ollama ps     12%/88% CPU/GPU

- **Same weights, different ID.** Its ID differs from the Mac's `2dd70431afed`, because the alias's manifest carries its
  own parameters (inferred from how Ollama builds manifests). Both files it's built from are listed in the public manifest
  of `gemma4:26b-a4b-it-qat`, which is saved in `../../2026-11-05/registry-check/`. `verify_report.py` checks that.
- **Hashes.** The model file was re-hashed on the server and matches its name. The projector file wasn't, and rests on its name.
- **Settings that differ from the Mac.** Context is 16384 against 65536, about 12% of the model runs on the CPU, and the
  cache is compressed. Kinchart sends its own temperature on each request, so the alias's default of 1 shouldn't apply.
