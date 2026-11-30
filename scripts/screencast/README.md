# Screencasts and screenshots

Everything here uses the made-up demo family (Sam, and Alex, Jamie and Pat
Example). Never record a real household.

Needs Docker, [vhs](https://github.com/charmbracelet/vhs), ffmpeg, Node, port
8080 free, and Ollama on this machine with `qwen2.5:7b-instruct`. Build the
image first so it matches the code: `docker build -t ghcr.io/swapanshridhar/tabberhealth:latest .`

```bash
scripts/screencast/record-deploy.sh   # out/deploy.mp4: install, setup code, wizard, demo family
scripts/screencast/screenshots.sh     # docs/media/*.png, from the TabberHealth it left running
```

- `deploy-start.tape`, `deploy-demo.tape`: the terminal parts (vhs).
- `deploy-browser.mjs`: the setup wizard (Playwright), with on-screen captions.
- `assemble.py`: joins the parts and speeds up the waits.
- `screenshots.mjs`: the README screenshots, light and dark, desktop and phone.
