"""Small fake Wikipedia pages that copy the structure of the real ones.

They cover both HTML layouts Wikipedia uses: the classic one (paragraphs directly
inside div.mw-parser-output) and the newer one (paragraphs inside <section>).
Use tools/check_live_sources.py to check the scraper against the live site.
"""
WIKI = "https://en.wikipedia.org/wiki/"

E_NUMBER_PAGE = """<html><body><div id="mw-content-text"><div class="mw-content-ltr mw-parser-output">
<p>E numbers are codes for substances used as food additives.</p>
<table class="wikitable sortable"><tbody>
<tr><th>Code</th><th>Name(s)</th><th>Colour</th><th>Status</th></tr>
<tr><td>E102</td><td>Tartrazine (FD&amp;C Yellow 5)</td><td>Yellow</td><td>Approved in the EU</td></tr>
<tr><td>E160a(ii)</td><td>Beta-carotene</td><td>Orange</td><td>Approved in the EU</td></tr>
</tbody></table>
<table class="wikitable"><tbody>
<tr><th>Code</th><th>Name(s)</th><th>Purpose</th><th>Status</th></tr>
<tr><td>E330</td><td>Citric acid</td><td>acid, acidity regulator</td><td>Approved</td></tr>
<tr><th>E999</th><td>Quillaia extract<sup class="reference">[3]</sup></td><td>foaming agent</td><td>Approved</td></tr>
<tr><td>E1520</td><td>Propylene glycol</td><td>humectant</td><td>Approved</td></tr>
<tr><td colspan="4">Some note spanning the table</td></tr>
<tr><td>E1521</td><td>Polyethylene glycol</td></tr>
</tbody></table>
</div></div></body></html>"""

# Newer "Parsoid" layout: content inside <section>, with a hatnote, an infobox and
# an IPA pronunciation guide that must all be skipped.
PROPYLENE_GLYCOL_PAGE = """<html><body><div id="mw-content-text">
<div class="mw-content-ltr mw-parser-output" lang="en">
<section data-mw-section-id="0">
<div class="shortdescription nomobile">Chemical compound</div>
<div role="note" class="hatnote navigation-not-searchable"><p>Not to be confused with the
other glycol compound that has a long name used here for testing purposes.</p></div>
<table class="infobox ib-chembox"><tbody><tr><td><p>Infobox text that is long enough to be a
paragraph but must never be used as the explanation.</p></td></tr></tbody></table>
<p class="mw-empty-elt"></p>
<p><b>Propylene glycol</b> (<span class="IPA">/ˈproʊpɪliːn ˈɡlaɪˌkɒl/</span>), also called
<b>propane-1,2-diol</b>, is a viscous, colorless liquid.<sup class="reference">[1]</sup>
It is almost odorless and has a faintly sweet taste. Its chemical formula is CH3CH(OH)CH2OH.
It is miscible with a broad range of solvents.</p>
</section></div></div></body></html>"""

# Classic layout.
QUILLAIA_PAGE = """<html><body><div class="mw-parser-output">
<p>Quillaja saponaria, the soap bark tree, is an evergreen tree in the family Quillajaceae,
native to warm temperate central Chile.[2] Extracts of its bark are used as foaming agents.</p>
</div></body></html>"""

SUMAC_PAGE = """<html><body><div class="mw-parser-output">
<p>Sumac is any of the roughly 35 species of flowering plants in the genus Rhus. The dried and
ground fruits are used as a spice in Middle Eastern cooking.</p></div></body></html>"""

DISAMBIGUATION_PAGE = """<html><body><div class="mw-parser-output">
<p><b>Mace</b> may refer to a weapon, a spice, or several other things listed on this page.</p>
<ul><li>Mace (spice)</li></ul></div></body></html>"""
