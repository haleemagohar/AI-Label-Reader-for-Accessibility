"""Tests for the web scraping layer: parsers, the polite web client and online lookups.

No test uses the real internet: `fake_internet` (see conftest.py) serves fake pages.
"""
import asyncio

import httpx

from glossary import glossary_builder
from glossary.glossary_builder import look_up_online, prefetch_e_number_table
from scraper.scrape_cache import ScrapeCache
from scraper.web_client import PoliteWebClient
from scraper.wikipedia_scraper import (
    article_url,
    extract_wikipedia_paragraph,
    parse_e_number_tables,
    shorten_to_sentences,
    tidy_wikipedia_text,
    title_candidates,
)
from wikipedia_pages import (
    DISAMBIGUATION_PAGE,
    E_NUMBER_PAGE,
    PROPYLENE_GLYCOL_PAGE,
    QUILLAIA_PAGE,
    SUMAC_PAGE,
    WIKI,
)


# ---------- parsers ----------

def test_e_number_tables_are_scraped():
    table = parse_e_number_tables(E_NUMBER_PAGE)
    assert table["E330"].name == "Citric acid"
    assert table["E330"].purpose == "acid, acidity regulator"
    assert table["E102"].name == "Tartrazine"  # "(FD&C Yellow 5)" removed
    assert table["E102"].purpose == "Yellow"   # colour table: the colour column
    assert table["E999"].name == "Quillaia extract"  # code in a <th>, citation removed
    assert table["E160a"].name == "Beta-carotene"    # "(ii)" suffix handled
    assert table["E1521"].purpose == ""              # short row: no purpose column
    assert "Code" not in table and len(table) == 6


def test_parser_finds_the_paragraph_in_the_newer_section_layout():
    paragraph = extract_wikipedia_paragraph(PROPYLENE_GLYCOL_PAGE)
    assert paragraph.startswith("Propylene glycol, also called propane-1,2-diol, is a viscous")
    assert "Infobox" not in paragraph and "confused" not in paragraph
    assert "[1]" not in paragraph and "ˈ" not in paragraph  # citations and IPA removed
    assert paragraph.count(". ") <= 1  # at most two sentences


def test_parser_finds_the_paragraph_in_the_classic_layout():
    paragraph = extract_wikipedia_paragraph(QUILLAIA_PAGE)
    assert paragraph.startswith("Quillaja saponaria, the soap bark tree")
    assert "[2]" not in paragraph


def test_disambiguation_and_empty_pages_give_no_explanation():
    assert extract_wikipedia_paragraph(DISAMBIGUATION_PAGE) is None
    assert extract_wikipedia_paragraph("<html></html>") is None
    assert extract_wikipedia_paragraph("<html><body><p>Too short.</p></body></html>") is None


def test_tidy_text_and_sentence_shortening():
    assert tidy_wikipedia_text("Salt [1] is (/sɔːlt/ listen) a mineral .") == "Salt is a mineral."
    text = "First sentence here. Second one here. Third one here."
    assert shorten_to_sentences(text, 2, 300) == "First sentence here. Second one here."
    long_sentence = "word " * 100
    shortened = shorten_to_sentences(long_sentence.strip(), 2, 50)
    assert len(shortened) <= 53 and shortened.endswith("...")


def test_article_urls_and_title_candidates():
    assert article_url("skim milk POWDER") == WIKI + "Skim_milk_powder"
    assert article_url("MSG") == WIKI + "MSG"
    assert title_candidates("Dried Sumac") == ["Dried Sumac", "Sumac"]
    assert title_candidates("Sumac") == ["Sumac"]


# ---------- polite web client ----------

def run(coroutine):
    return asyncio.run(coroutine)


def test_robots_txt_is_obeyed(fake_internet):
    internet = fake_internet({
        "https://en.wikipedia.org/robots.txt": "User-agent: *\nDisallow: /wiki/Secret\n",
        WIKI + "Secret": "<p>hidden</p>",
        WIKI + "Open": "<p>open</p>",
    })

    async def scenario():
        async with PoliteWebClient(transport=internet.transport) as client:
            return await client.fetch_html(WIKI + "Secret"), await client.fetch_html(WIKI + "Open")

    secret, open_page = run(scenario())
    assert secret is None and open_page == "<p>open</p>"
    assert internet.count("/wiki/Secret") == 0  # never even requested
    assert internet.count("robots.txt") == 1    # robots.txt read once per site


def test_missing_robots_txt_allows_but_server_error_blocks(fake_internet):
    async def fetch(robots_answer):
        internet = fake_internet({"https://en.wikipedia.org/robots.txt": robots_answer, WIKI + "Page": "ok"})
        async with PoliteWebClient(transport=internet.transport) as client:
            return await client.fetch_html(WIKI + "Page")

    assert run(fetch(404)) == "ok"
    assert run(fetch(503)) is None


def test_network_errors_and_bad_status_return_none(fake_internet):
    def broken(request):
        raise httpx.ConnectError("no network", request=request)

    internet = fake_internet({WIKI + "Broken": broken, WIKI + "Gone": 410})

    async def scenario():
        async with PoliteWebClient(transport=internet.transport) as client:
            return await client.fetch_html(WIKI + "Broken"), await client.fetch_html(WIKI + "Gone")

    assert run(scenario()) == (None, None)


def test_concurrency_limit_is_respected():
    active = {"now": 0, "most": 0}

    async def slow_handler(request):
        active["now"] += 1
        active["most"] = max(active["most"], active["now"])
        await asyncio.sleep(0.02)
        active["now"] -= 1
        return httpx.Response(200, text="User-agent: *\n" if request.url.path == "/robots.txt" else "page")

    async def scenario():
        async with PoliteWebClient(transport=httpx.MockTransport(slow_handler), max_concurrent_requests=2) as client:
            return await asyncio.gather(*(client.fetch_html(f"{WIKI}Page{index}") for index in range(8)))

    results = run(scenario())
    assert results == ["page"] * 8
    assert active["most"] <= 2


# ---------- online lookups (glossary builder) ----------

def wikipedia_site(fake_internet, **extra_pages):
    pages = {
        WIKI + "E_number": E_NUMBER_PAGE,
        WIKI + "Propylene_glycol": PROPYLENE_GLYCOL_PAGE,
        WIKI + "Quillaia_extract": QUILLAIA_PAGE,
        WIKI + "Sumac": SUMAC_PAGE,
    }
    pages.update({WIKI + title: page for title, page in extra_pages.items()})
    return fake_internet(pages)


def test_unknown_e_number_and_ingredient_are_explained_from_wikipedia(fake_internet):
    internet = wikipedia_site(fake_internet)
    entries = run(look_up_online(["E1520", "Dried Sumac"], transport=internet.transport))
    by_term = {entry.term: entry for entry in entries}
    assert by_term["Propylene glycol (E1520)"].definition.endswith("Used as: humectant.")
    assert by_term["Propylene glycol (E1520)"].source == "Wikipedia"
    assert by_term["Dried Sumac"].definition.startswith("Sumac is any of")  # second title tried


def test_terms_that_cannot_be_found_are_skipped(fake_internet):
    internet = wikipedia_site(fake_internet, Mace=DISAMBIGUATION_PAGE)
    assert run(look_up_online(["E7777", "Zzyzx extract", "Mace"], transport=internet.transport)) == []


def test_online_lookups_are_limited(fake_internet):
    internet = wikipedia_site(fake_internet)
    terms = [f"Thing {index}" for index in range(10)]
    run(look_up_online(terms, limit=3, transport=internet.transport))
    assert internet.count("/wiki/Thing") == 3


def test_slow_websites_cannot_freeze_the_scan():
    async def never_answers(request):
        await asyncio.sleep(5)
        return httpx.Response(200, text="late")

    entries = run(look_up_online(["Slow thing"], transport=httpx.MockTransport(never_answers),
                                 total_timeout_seconds=0.2))
    assert entries == []


def test_cache_avoids_downloading_twice(fake_internet, tmp_path):
    cache_file = tmp_path / "cache.json"
    first = wikipedia_site(fake_internet)
    run(look_up_online(["E1520"], transport=first.transport, cache=ScrapeCache(cache_file)))
    assert cache_file.exists()

    glossary_builder.reset_memory_cache()
    second = wikipedia_site(fake_internet)
    entries = run(look_up_online(["E1520"], transport=second.transport, cache=ScrapeCache(cache_file)))
    assert entries[0].term == "Propylene glycol (E1520)"
    assert second.requested_urls == []  # answered completely from the cache file


def test_damaged_or_old_cache_is_ignored(tmp_path):
    cache_file = tmp_path / "cache.json"
    cache_file.write_text("{ this is not json")
    assert ScrapeCache(cache_file).get("anything") is None

    old_cache = ScrapeCache(cache_file, max_age_days=0)
    old_cache.put("key", "value")
    old_cache._entries["key"]["saved_at"] -= 10
    assert old_cache.get("key") is None


def test_prefetch_loads_the_table_once_and_never_raises(fake_internet):
    internet = wikipedia_site(fake_internet)
    run(prefetch_e_number_table(transport=internet.transport))
    run(look_up_online(["E330"], transport=internet.transport))
    assert internet.count("/wiki/E_number") == 1  # the second call used the prefetched table

    def broken(request):
        raise httpx.ConnectError("offline", request=request)

    run(prefetch_e_number_table(transport=httpx.MockTransport(broken)))  # must not raise
