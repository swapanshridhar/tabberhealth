# The deployed TabberHealth image, end to end

One run of `evals/e2e_deployed.py` on image `a21c937` on the household server, with a throwaway container on the live install's own network, its own empty data folder and made-up data only, and home-chat on the shared GPU server as the AI. It was removed afterwards, and the live container's ID, start time and restart count didn't change.

| | Result |
|---|---|
| Network | DNS, certificate and key fine; the firewall lets the AI through and stops the internet |
| Setup | First account, notice, connection test |
| Check this model | Good on all three: reports 22 of 22, scan 8 of 8, Ask quoted the values right |
| Clear report, text | 15 of 15 |
| Lightly marked scan, page image | 11 of 11 |
| Heavily marked scan, page image | 16 of 17 |
| Scan, OCR | 15 of 17 |
| Silent errors, wrong dates | None |
| Ask | 11 of 11 came back in 1 to 7 s, with the help note on all 6 urgent and crisis questions |
| Memory | Test copy about 360 MB |

It shows the deployed image works on this path. It isn't a measure of answer quality: few questions, none read blind. It covers 4 scans, not the 24 cut short in `../household-server`.

Not covered: the setup form in a browser, single sign-on, backups, a large upload, and the new screens on this server.
