# Product Backlog — AI Label Reader for Accessibility

## Purpose

This backlog lists the features of the application in priority order. The priorities and
features are those of the initial backlog; the **Status** column shows what was delivered in
the submitted version. Items added during development are listed at the end.

## High Priority

| ID | Feature | Status |
|---|---|---|
| P1 | **Capture or upload a product label image:** allow users to provide an image of a product label. | Partly: open an image file or paste one; camera capture is future work |
| P2 | **Extract text using OCR:** recognize printed text from the uploaded image. | Done (OCR.space web API) |
| P3 | **Read extracted text aloud:** provide text-to-speech functionality for accessibility. | Done |
| P4 | **Handle errors:** inform users when an image cannot be read or contains no detectable text. | Done |

## Medium Priority

| ID | Feature | Status |
|---|---|---|
| P5 | **Plain-language summary:** provide a short, easier-to-understand summary of extracted information. | Done (allergens and warnings first) |
| P6 | **Audio controls:** allow users to play, pause, and replay spoken text. | Done (also resume, stop and replay) |
| P7 | **Accessible interface:** use clear labels, readable text, and straightforward navigation. | Done (screen-reader support is partial) |

## Low Priority

| ID | Feature | Status |
|---|---|---|
| P8 | **Adjustable speech speed:** let users adjust how quickly the text is spoken. | Done (text size can also be adjusted) |
| P9 | **Multiple language support:** explore support for additional languages. | Future work (English only) |
| P10 | **Scan history:** consider allowing users to revisit previously scanned labels. | Partly: reports can be saved as text files |

## Added During Development

| ID | Feature | Status |
|---|---|---|
| P11 | **Ingredient explanations:** explain ingredients and additives in plain words (built-in guide, then Wikipedia web scraping). | Done |
| P12 | **Safety first:** highlight allergens, possible traces, "free from" claims, warnings and expired dates. | Done |
| P13 | **Save report:** save the summary, explanations and full text as a text file. | Done |
| P14 | **Own OCR key:** let users enter their own free OCR.space API key. | Done |
| P15 | **Windows .exe:** a single program file that runs without Python. | Done (built with `build_exe.bat`) |

## Assumptions and Limitations

* Users can provide a reasonably clear image of a product label.
* OCR accuracy may be affected by blurry images, poor lighting, unusual fonts, glare and curved packaging.
* This version supports English labels only.
* An internet connection is needed for text recognition.
* The backlog was updated as requirements evolved.
