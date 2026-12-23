Open a fresh Claude session with only the folder D:\workspace\SAR-Blind-V4 available. Give it the text below.

---

Perform a blind provisional review of all 17 anonymous HH/HV windows in D:\workspace\SAR-Blind-V4. Use only the supplied folder and a Python interpreter with NumPy. Do not read shared notes, prior conversations, the project, metadata from other directories or any predictions. No network or external contact.

Start by verifying the SHA-256 of manifest.json against 2c420731a1081f96269b41b6e470136849baafdb704d039e13d95904c9906670 and all 35 listed inputs. Stop if any check fails, review.json exists, or there are unexpected files.

Follow REVIEW.md exactly. Inspect both bands of every window, including weak returns and close neighbours. Do not assume a vessel count. Record alternative explanations and all limitations. Use allow_pickle=False. Write only review.json in this folder. Never declare a window empty. Keep all annotations provisional. Do not calculate detector performance.

Check the output schema and rerun the input hash checks. Return the review SHA-256, coverage, provisional counts, uncertain cases, and any incomplete work.
