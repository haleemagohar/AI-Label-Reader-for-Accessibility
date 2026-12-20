# AI Label Reader for Accessibility

A Windows desktop app for people with **low vision** or **reading
difficulties such as dyslexia**. You choose a photo of a product label and the app:

1. **Reads the text** with OCR.
2. **Summarize it in plain language**, safety first: allergens, possible traces, "free
from" claims, warnings, expiry date (and whether it has passed), main ingredients,
additives (E-numbers and INS numbers), nutrition, amounts, storage and diet labels.
3. **Explains the ingredients** in simple words: a built-in guide of 170 ingredients and
additives first, then **web scraping** of Wikipedia for anything it does not know.
4. **Reads everything aloud** (summary, explanations, full text or all of it), with pause,
resume, stop and speed control.

> Safety note: OCR can misread words. The app always reminds the user to check the
> original label if they have an allergy. It is a reading aid, not a medical device.



## Group members

|Name|Roll No.|GitHub username|Initial responsibility|
|-|-:|-|-|
|Roshaan Rehman|38|roshaanrehman|Requirements documentation and OCR module|
|Haleema Gohar|14|haleemagohar|GitHub repository management, text-to-speech module and product backlog|

## Intended users

* People with low vision
* People with reading difficulties such as dyslexia
* Elderly users
* Caregivers helping someone read labels

## Project documentation

* [Requirements document](docs/requirements.pdf) (initial proposal, v0.1.0, kept unchanged)
* [Product backlog](docs/backlog.md) (with the status of every item, including what changed in practice)



## 1\. Setup (Windows, PowerShell)

Requirements: Windows 10 or 11 (64-bit), Python 3.10 or newer (tested on 3.12 and 3.14),
internet access. Nothing else needs to be installed (no Tesseract).

> \*\*OneDrive warning:\*\* put the project in a normal folder such as `C:\\dev`, not inside
> OneDrive. OneDrive locks and syncs files while pip and PyInstaller write thousands of
> them, which causes random "Access is denied" errors and very slow installs.

```powershell
cd C:\\dev\\AI-Label-Reader-for-Accessibility
py -3 -m venv .venv
.\\.venv\\Scripts\\python.exe -m pip install --upgrade pip
.\\.venv\\Scripts\\python.exe -m pip install -r requirements-dev.txt
```

We call `.\\.venv\\Scripts\\python.exe` directly instead of "activating" the virtual
environment, because PowerShell often blocks the activation script.

Run the app:

```powershell
.\\.venv\\Scripts\\python.exe src\\main.py
```

Run the tests:

```powershell
.\\.venv\\Scripts\\python.exe -m pytest -q
```

Build the .exe (result: `dist\\AILabelReader.exe`):

```powershell
.\\build\_exe.bat
```



## 2\. Using the app

|Action|Button|Keyboard|
|-|-|-|
|Open a label photo|Open label photo|Ctrl+O|
|Paste a photo or screenshot|Paste photo|Ctrl+V|
|Read the summary / explanations / full text / everything|Read ...|Ctrl+1 / Ctrl+2 / Ctrl+3 / Ctrl+R|
|Pause or resume reading|Pause|Ctrl+P|
|Stop reading|Stop|Esc|
|Slower / faster speech|speed slider (arrow keys)|Ctrl+\[ / Ctrl+]|
|Bigger / smaller text|A+ / A-|Ctrl+Plus / Ctrl+Minus|
|Light / dark high-contrast colours|Dark colours|Ctrl+T|
|Save the report as a text file|File menu|Ctrl+S|
|Next result tab||Ctrl+Tab|
|Help (all shortcuts)|Help|F1|
|Menu bar||Alt|

After a scan the summary is read aloud automatically (this can be switched off in the
**Settings** menu, together with spoken status messages and online look-ups).
Settings are remembered between runs.

**Tips for good photos:** good light, no glare, the label filling the photo, text the right
way up (phone photo rotation is corrected automatically).

\---

## 3\. Architecture

```
src/
├── main.py                 start-up: logging, display scaling, settings, window
├── config.py               every fixed number and URL in one place (no magic numbers)
├── app\_paths.py            where settings, the log file and the cache are stored
├── settings.py             user settings, saved as JSON (defensive loading)
├── app\_service.py          the pipeline: image -> LabelReport (no interface code)
├── ocr/
│   └── ocr\_client.py       OCR.space web API (async httpx), image preparation, errors
├── summarizer/
│   ├── text\_tools.py       small text helpers
│   ├── ingredients.py      finds the ingredient list, E-numbers and INS numbers
│   ├── allergens.py        allergens, traces, "free from" claims, conflicts
│   ├── label\_facts.py      nutrition, amounts, dates, storage, warnings, diet labels
│   └── summarizer.py       puts the facts together, safety information first
├── glossary/
│   ├── ingredient\_guide.py built-in plain-language guide (170 entries, offline)
│   └── glossary\_builder.py built-in guide first, then online look-ups (async)
├── scraper/
│   ├── web\_client.py       polite async web client: robots.txt, User-Agent, limits
│   ├── wikipedia\_scraper.py BeautifulSoup parsers for Wikipedia pages
│   └── scrape\_cache.py     30-day JSON cache of scraped results
├── tts/
│   ├── speech\_text.py      makes "12g", "1/2", "12/2027" sound natural
│   └── speaker.py          one speech thread; Windows SAPI, pyttsx3 fallback
└── gui/
    ├── theme.py            high-contrast colours, fonts, display scaling
    ├── widgets.py          scrollable panel that follows keyboard focus
    └── main\_window.py      the Tkinter window
tests/                      180 automated tests (pytest), no internet needed
tools/
├── check\_live\_sources.py   checks the real OCR.space and Wikipedia from your PC
└── speech\_check.py         scripted listening test for Windows speech
```

**Data flow:** photo → `ocr\_client` (web API) → raw text → `summarizer` (summary) +
`glossary\_builder` (explanations: built-in guide, then `scraper`) → `LabelReport` →
`main\_window` shows it and `speaker` reads it.

**Threads:** the window runs on the main thread. A scan runs `asyncio` on a worker thread.
Speech runs on one long-lived speech thread. Worker threads never touch widgets: they put
small jobs on a queue that the main thread runs every 50 ms (Tkinter is not thread-safe).

\---

## 4\. How each course requirement is met

|Requirement|Where and how|
|-|-|
|**Functions / modular programming**|6 packages and 21 modules, each with one job (see the tree above). Small functions with docstrings and type hints; `app\_service.py` keeps the logic separate from the interface, so it can be tested without a window.|
|**Web scraping**|`scraper/wikipedia\_scraper.py` uses **BeautifulSoup** to scrape the tables on Wikipedia's "E number" page (code, name, purpose) and the first paragraph of ingredient articles. `scraper/web\_client.py` reads each site's **robots.txt** and obeys it, sends an honest User-Agent and limits parallel requests. Results are cached for 30 days.|
|**Async where it makes sense**|Network waiting is where async helps. `ocr\_client.extract\_text` is async (httpx). While the OCR request waits, the E-number table is downloaded **at the same time** (`asyncio.gather` in `app\_service.analyze\_label`). Several Wikipedia pages are fetched **concurrently** (`asyncio.gather` + `asyncio.Semaphore`), with a total time limit (`asyncio.wait\_for`) so a slow site never freezes the scan.|
|**Meaningful names, readability, clean code**|Descriptive names (`find\_ingredient\_list`, `build\_allergen\_report`), constants in `config.py` and at the top of modules instead of magic numbers, docstrings explaining *why*, type hints, no unused code (checked with pyflakes).|
|**Defensive programming**|Input checks (file exists, type, real image, size); every network call has a timeout and turns failures into clear messages (`OcrError.kind`: rate limit, bad key, no text, network); one automatic retry for temporary errors; damaged settings/cache files fall back to defaults; atomic file writes; scraped explanations are optional and can never break a scan; allergen detection errs on the side of reporting; stale results from an older scan are ignored; a crash handler logs unexpected errors to a file.|
|**Use of an API**|The **OCR.space REST API** (multipart POST with an API key, JSON answer). Windows **SAPI** (speech API) is used through COM.|
|**Dependency and package managers**|`pip` + `venv`, `requirements.txt` (run) and `requirements-dev.txt` (tests and build), with Windows-only packages marked `; sys\_platform == "win32"`. `pyproject.toml` holds the project data and pytest settings.|
|**.exe for Windows**|`build\_exe.bat` runs the tests, then PyInstaller (`--onefile --windowed`) builds `dist\\AILabelReader.exe`, which needs no Python on the target PC.|

\---

## 5\. Testing

* `tests/` contains 180 automated tests (pytest). They need no internet and no speakers:
the OCR API and Wikipedia are replaced by fake web servers (`httpx.MockTransport`), and
the voice by a fake voice that records what would be said.
* The summarizer tests use realistic OCR output: a US Nutrition Facts panel, EU labels with
decimal commas, a Pakistani label with INS numbers, OCR typos ("lNGREDlENTS", "1Og"),
hyphenated line breaks, "may contain" variants, "free from" claims and false friends such
as coconut milk and cocoa butter.
* `tests/test\_gui.py` opens the real window and drives it (it is skipped if there is no screen).
* `tools/check\_live\_sources.py` and `tools/speech\_check.py` check the parts that need the
real internet and real Windows speech.

\---

## 6\. Known limitations

* **OCR quality decides everything.** Blurry, curved, shiny or very small text gives poor
results. Text in bold (often used for allergens in Europe) is not detected as bold.
* **English labels only.** The summary rules and the guide are English; OCR is set to English.
* **Rule-based summary.** It understands common label layouts. Unusual layouts may be
summarised partly; the full text is always available.
* **Dates** like 03/04/2027 are ambiguous (3 April or March 4) and are shown as printed,
without the "already passed" check.
* **Online explanations** come from Wikipedia and can use harder words than the built-in guide.
If Wikipedia changes its page layout, the scraper may need updating (`tools/check\_live\_sources.py`
shows this). Open Food Facts is not scraped because its robots.txt forbids it.
* **Shared demo OCR key** is rate limited; use your own free key.
* **Screen readers:** Tkinter gives screen readers (NVDA, Narrator) only partial access. The
menu bar and message boxes are standard Windows controls and are read; the result text is
best heard through the app's own speech.
* **The .exe** runs on 64-bit Windows 10 and 11. Windows 7/8 are not supported by Python 3.10+.
Unsigned .exe files can trigger a SmartScreen warning ("More info" > "Run anyway").
* **Speech** uses the voices installed in Windows (Settings > Time \& language > Speech).

\---

## 7\. Development approach and version

The project follows an iterative Agile approach: requirements are refined as development
and testing progress, and Git branches, commits and tags record meaningful changes.

* Requirements baseline: **v0.1.0**, the initial proposal in `docs/requirements.pdf`, kept unchanged.
The status of each planned feature in the delivered application is in `docs/backlog.md`.
* Application version: **4.0** 

