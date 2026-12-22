# ScanProof

Reads the ten values off a scanned supplier invoice, checks the maths, and asks a person only about what it isn't sure of.

![A 50-second walkthrough: a scan is read, a wrong total is caught, a stamped date is asked about, and a resent invoice is rejected](docs/demo.gif)

[Still image](docs/screen.png) · [Video file](docs/demo.mp4)

## The problem

Many document systems can read a PDF that contains text. A scan is only a picture, so someone types it in by hand. Reading it with AI is easy to demo and hard to trust: a wrong total looks exactly like a right one.

So ScanProof is built around one rule: **no value is called confirmed on the word of a single read.** The one exception is the currency sign.

## Results

Measured on 60 held-out scans in four languages. Two of the seven page designs were never used while building it.

| | |
|---|---|
| Values read correctly | **563 of 600 (93.8%)** |
| Wrong values not flagged to a person | **2** |
| Invoices marked ready | 23 of 60 |
| Marked ready and fully correct | **23 of 23** |
| Tidy scans | 180 of 180 |
| Rough photocopies | 179 of 200 |
| Time per page | about 4 seconds on 1 CPU core |
| Cost per page | nothing, no AI key is needed |

**Read these numbers with care.** The scans are computer-made: invented suppliers, drawn in code, then tilted, blurred, shaded and stamped. Real paper will be harder. Every mistake is listed in [`eval/results_rules.json`](eval/results_rules.json).

There was an earlier test set. The reader scored 87.3% on it, and those failures were used to fix it. After that it no longer counted as unseen, so it became a tuning set and the 60 scans above were generated, with two new designs. `python data/make_invoices.py` draws all three sets again, including that old one (`data/dev2`).

### Check it yourself

```bash
python -m pytest -q                 # 41 tests
python -m eval.run_eval test        # reads all 60 scans again, takes a few minutes
```

## Run it

```bash
docker build -t scanproof . && docker run -p 7860:7860 scanproof
```

Open http://localhost:7860 and press **Read the 6 sample scans**.

Without Docker: install Tesseract 5 with the `ita`, `deu` and `fra` language packs, run `pip install -r requirements.txt`, then `uvicorn scanproof.main:app --port 7860`.

## How it works

1. **Clean the page** (`scan.py`). Remove shadows, straighten the tilt, fade coloured stamps, erase table lines.
2. **Read it** (`rules.py`). Find each value by its label and position. Labels in Italian, German, French and English.
3. **Confirm it** (`reader.py`). Each value needs a second piece of evidence: a separate close-up read, a sum that adds up exactly, or a VAT check digit. If the evidence disagrees, a person decides.
4. **Check it** (`checks.py`). Plain code, not AI: wrong sums, missing purchase orders, resent invoices, invalid Italian VAT numbers, odd tax rates, impossible dates.
5. **Review it** (`main.py`, `static/`). The person sees the doubtful values first, each beside a cut-out of the scan. The server refuses to approve while anything is open.

### Using a vision model

Set `GEMINI_API_KEY` and Gemini reads the page first. The text reader must then find each of its values printed on the page, or a person is asked. So the model can't approve its own answer. If the API fails, the built-in reader takes over.

This path is tested with a stubbed model. It has not been run against the live API or scored on the 60 scans yet. To score it: `python -m eval.run_eval test --engine gemini --write`.

## Why these choices

- **No AI by default.** The baseline costs nothing, runs offline and gives the same answer twice. A model now has a number to beat.
- **A blank beats a guess.** Of the 37 misses, 31 are blanks and 4 are wrong values sent to a person. A blank costs a few seconds of typing. A wrong total costs money.
- **Rules live in code.** An accountant can follow `checks.py`. Nobody can audit a prompt.
- **No agent framework.** The steps always run in the same order, so a graph would add parts without adding anything useful.

## What it doesn't do yet

- Handwriting, or several invoices in one file.
- Line items. It reads the header and the totals.
- Invoices with several tax rates. It flags them for a person.
- Its weakest design is the old monospace print-out: 68 of 80 values.

## About

Built by [Abhiram Bangaru](https://github.com/abhiram-120) with Claude Code. The ten fields match the invoice form in ExtraCompass's public Document Desk demo, where scanned pages are typed in by hand. This is an independent project, not affiliated with ExtraCompass.
