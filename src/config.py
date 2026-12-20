"""Central configuration for the AI Label Reader.

Every fixed number the program uses lives here so it is easy to see and change the behaviour in one place.
"""
import os

APP_NAME = "AI Label Reader"
APP_VERSION = "4.0"
APP_FOLDER_NAME = "AILabelReader" 

# --- OCR API (OCR.space) -------------------------------------------------------
OCR_API_URL = "https://api.ocr.space/parse/image"
# "helloworld" is OCR.space's public demo key. It is shared by everyone and is often
# rate limited. Get your own free key at https://ocr.space/ocrapi and either set the
# OCR_SPACE_API_KEY environment variable or enter it in the app (Settings menu).
DEMO_OCR_API_KEY = "helloworld"
OCR_API_KEY_ENV_VARIABLE = "OCR_SPACE_API_KEY"
OCR_LANGUAGE = "eng"
OCR_ENGINE = "2"  # engine 2 is better at product labels and mixed fonts
OCR_MAX_ATTEMPTS = 2  # one retry for temporary problems (timeouts, server errors)
OCR_RETRY_DELAY_SECONDS = 2.0

# --- Image handling ------------------------------------------------------------
MAX_IMAGE_BYTES = 1_000_000  # OCR.space free tier upload limit (1 MB)
MIN_IMAGE_SIDE_PIXELS = 50  # smaller images cannot contain readable label text
SUPPORTED_EXTENSIONS = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif", ".tif", ".tiff")

# --- Networking ----------------------------------------------------------------
OCR_TIMEOUT_SECONDS = 45
SCRAPE_TIMEOUT_SECONDS = 12
ONLINE_LOOKUP_TOTAL_SECONDS = 25  # never keep the user waiting longer than this
MAX_CONCURRENT_REQUESTS = 4

CONTACT = os.getenv("LABEL_READER_CONTACT", "haleemagohar.ims.edu@gmail.com")
USER_AGENT = f"AILabelReader/{APP_VERSION} (university accessibility project; {CONTACT})"

# --- Web scraping sources --------------------------------------------------------
WIKIPEDIA_BASE_URL = "https://en.wikipedia.org/wiki/"
WIKIPEDIA_E_NUMBER_PAGE = "E_number"
SCRAPE_CACHE_DAYS = 30  # scraped explanations are reused for this long

# --- Summary and explanation limits ----------------------------------------------
MAX_INGREDIENTS_TO_EXPLAIN = 30
MAX_E_NUMBERS_TO_EXPLAIN = 15
MAX_BUILT_IN_EXPLANATIONS = 25
MAX_ONLINE_LOOKUPS = 4  # keeps us polite to Wikipedia and the scan fast
MAX_DEFINITION_CHARACTERS = 320
MAX_DEFINITION_SENTENCES = 2

# --- Speech ----------------------------------------------------------------------
DEFAULT_SPEECH_RATE = 160  # words per minute
MIN_SPEECH_RATE = 80
MAX_SPEECH_RATE = 260
SPEECH_RATE_STEP = 10
MAX_SPEECH_CHUNK_CHARACTERS = 180

# --- Display ---------------------------------------------------------------------
DEFAULT_FONT_SIZE = 16
MIN_FONT_SIZE = 11
MAX_FONT_SIZE = 32
FONT_SIZE_STEP = 2
