"""One string table for the pilot report, with an ``en`` and a ``ka`` entry per key (SPEC-025 FR-11).

No renderer text lives outside this table: a missing ``ka`` key fails the build naming the key, and
the Georgian prose is the text the FR-11a review record hashes. Values may carry ``{placeholders}``
filled by the renderer. The HTML of the two languages is rendered from the same keys in the same
order, so their structure cannot drift apart.

Lives in ``application`` so the use case can validate completeness and hash the Georgian column
without importing the presentation layer; the presentation module re-exports it.
"""

from __future__ import annotations

from collections.abc import Mapping

STRING_TABLE: dict[str, dict[str, str]] = {}


def _entry(key: str, en: str, ka: str) -> None:
    """Record one bilingual entry."""
    STRING_TABLE[key] = {"en": en, "ka": ka}


# --- title, scope and section headings -----------------------------------------------------

_entry(
    "title",
    "What Georgian TV channels' websites put on the agenda — November 2026 (pilot)",
    "რას აქცევდა ქართული ტელეარხების ვებგვერდები დღის წესრიგში — 2026 წლის ნოემბერი (პილოტი)",
)
_entry(
    "scope",
    "This report describes what the websites of six Georgian TV channels published between "
    "{window_start} and {window_end}. The two camps are {pro_full} and {opp_full}; the classification "
    "is the project's own judgement (D-048).",
    "ეს ანგარიში აღწერს, თუ რას აქვეყნებდა ექვსი ქართული ტელეარხის ვებგვერდი {window_start} — "
    "{window_end} პერიოდში. ორი ბანაკია: {pro_full} და {opp_full}; კლასიფიკაცია პროექტის "
    "საკუთარი შეფასებაა (D-048).",
)
_entry("h_findings", "Key findings", "მთავარი დასკვნები")
_entry("h_monitored", "What we monitored", "რას ვაკვირდებოდით")
_entry("h_agenda", "The agenda", "დღის წესრიგი")
_entry("h_camps", "Where the camps differ", "სად განსხვავდება ბანაკები")
_entry("h_timeline", "When subjects peaked", "როდის მწვერვალობდა თემები")
_entry("h_examples", "Example headlines", "მაგალითი სათაურები")
_entry("h_limits", "How to read this / limits", "როგორ უნდა წაიკითხოთ ეს / შეზღუდვები")
_entry("h_annex", "Method annex", "მეთოდური დანართი")

# --- camps and outlets ----------------------------------------------------------------------

_entry(
    "camp.pro.full",
    "outlets the project classifies as pro-government",
    "მედიასაშუალებები, რომლებსაც პროექტი მთავრობის მხარდამჭერებად კლასიფიცირებს",
)
_entry(
    "camp.opp.full",
    "outlets the project classifies as opposition-leaning",
    "მედიასაშუალებები, რომლებსაც პროექტი ოპოზიციურად კლასიფიცირებს",
)
_entry("camp.pro", "pro-government", "მთავრობის მხარდამჭერი")
_entry("camp.opp", "opposition-leaning", "ოპოზიციური")

_entry("outlet.imedi", "Imedi", "იმედი")
_entry("outlet.rustavi2", "Rustavi 2", "რუსთავი 2")
_entry("outlet.postv", "POSTV", "POSTV")
_entry("outlet.gpb", "GPB (First Channel)", "პირველი არხი")
_entry("outlet.tvpirveli", "TV Pirveli", "TV პირველი")
_entry("outlet.formula", "Formula", "ფორმულა")

# --- table columns --------------------------------------------------------------------------

_entry("col.rank", "rank", "ადგილი")
_entry("col.topic", "topic", "თემა")
_entry("col.pooled", "P(t) pooled", "P(t) გაერთიანებული")
_entry("col.n", "n", "n")
_entry("col.outlet", "outlet", "მედიასაშუალება")
_entry("col.camp", "camp", "ბანაკი")
_entry("col.collected", "collected", "შეგროვებული")
_entry("col.with_text", "with text", "ტექსტით")
_entry("col.modelled", "modelled", "მოდელირებული")
_entry("col.with_text_share", "with-text share", "ტექსტის წილი")
_entry("col.exclusion", "exclusion", "გამორიცხვა")
_entry("col.pro_share", "S(t,pro)", "S(t,pro)")
_entry("col.opp_share", "S(t,opp)", "S(t,opp)")
_entry("col.gap", "gap (pp)", "სხვაობა (პპ)")
_entry("col.ratio", "ratio", "თანაფარდობა")
_entry("col.split", "split", "გაყოფილი")

_entry(
    "monitored.excluded",
    "Listed for completeness, never in a figure: {sources}.",
    "სისრულისთვის ჩამოთვლილი, არც ერთ ციფრში არ შედის: {sources}.",
)
_entry("exclusion.not_tv", "not a TV outlet", "არ არის ტელეარხი")

# --- section notes and labels ---------------------------------------------------------------

_entry(
    "agenda.note",
    "P(t) is the pooled share over the six TV outlets; the totals rows close the table to 100.0 %.",
    "P(t) არის გაერთიანებული წილი ექვსი ტელეარხის მიხედვით; ჯამის სტრიქონები ცხრილს 100.0 %-მდე აყვანს.",
)
_entry("totals.other", "other topics ({n})", "სხვა თემები ({n})")
_entry("totals.not_assigned", "not assigned to any topic", "არცერთ თემას არ მიეკუთვნა")
_entry(
    "camps.note",
    "Camp share is the unweighted mean of the outlet shares; each outlet counts equally.",
    "ბანაკის წილი მედიასაშუალებების წილების შეუწონავი საშუალოა; ყველა მედიასაშუალება თანაბრად ითვლება.",
)
_entry("camps.positive", "Largest positive gaps", "ყველაზე დიდი დადებითი სხვაობები")
_entry("camps.negative", "Largest negative gaps", "ყველაზე დიდი უარყოფითი სხვაობები")
_entry("highlights.empty", "No topic in this direction.", "ამ მიმართულებით თემა არ არის.")
_entry("camp.only_pro", "pro-government outlets only", "მხოლოდ მთავრობის მხარდამჭერები")
_entry("camp.only_opp", "opposition-leaning outlets only", "მხოლოდ ოპოზიციური")
_entry(
    "split.yes",
    "split: the two opposition-leaning outlets differ",
    "გაყოფილია: ორი ოპოზიციური მედიასაშუალება განსხვავდება",
)
_entry("split.no", "not split", "არ არის გაყოფილი")
_entry(
    "timeline.caption",
    "The camps differ in volume, so the panels show timing, not size. Shared x-axis: "
    "{window_start} to {window_end}.",
    "ბანაკები მოცულობით განსხვავდებიან, ამიტომ პანელები დროს აჩვენებენ და არა ზომას. საერთო ღერძი: "
    "{window_start} — {window_end}.",
)
_entry(
    "examples.note",
    "Representative headlines are recomputed from the run's stored vectors over the six TV outlets "
    "and are shown as published.",
    "მაგალითი სათაურები ხელახლა გამოითვლება რბენის შენახული ვექტორებიდან ექვსი ტელეარხის მიხედვით და "
    "ნაჩვენებია ისე, როგორც გამოქვეყნდა.",
)
_entry("examples.original", "original Georgian text", "ორიგინალი ქართული ტექსტი")
_entry("examples.item", "{outlet}, {date}", "{outlet}, {date}")

# --- how to read this / limits (FR-10) ------------------------------------------------------

_entry(
    "limits.websites",
    "The source is the channels' websites, not broadcast airtime; no figure here measures airtime.",
    "წყარო არხების ვებგვერდებია და არა ეთერის დრო; არც ერთი ციფრი ეთერის დროს არ ზომავს.",
)
_entry(
    "limits.outlier",
    "{share} of the six-outlet modelled publications are outliers, unassigned to any topic.",
    "ექვსი ტელეარხის მოდელირებული პუბლიკაციების {share} არის გამოკვეთილი და არცერთ თემას არ მიეკუთვნა.",
)
_entry(
    "limits.named",
    "{share} of the six-outlet modelled publications fall in the {n} named topics.",
    "ექვსი ტელეარხის მოდელირებული პუბლიკაციების {share} {n} დასახელებულ თემაზე მოდის.",
)
_entry(
    "limits.verified",
    "Only {n} of {total} topics were verified (G3).",
    "ვერიფიცირდა მხოლოდ {n} თემა {total}-დან (G3).",
)
_entry(
    "limits.leanings",
    "The camp labels are the project's own classification (D-048).",
    "ბანაკების კუთვნილება პროექტის საკუთარი კლასიფიკაციაა (D-048).",
)
_entry(
    "limits.opp_formula",
    "The opposition-leaning camp has {n} outlets, and Formula is the smallest: {stored} collected, "
    "{with_text} with text.",
    "ოპოზიციურ ბანაკში {n} მედიასაშუალებაა და ყველაზე მცირეა ფორმულა: {stored} შეგროვებული, "
    "{with_text} ტექსტით.",
)
_entry(
    "limits.imedi_gap",
    "Imedi is missing {first} to {last} — no publication in the window is dated there.",
    "იმედს აკლია {first} — {last}: ამ დღეებში დათარიღებული პუბლიკაცია ფანჯარაში არ არის.",
)
_entry("limits.postv_body", "POSTV body coverage is {share}.", "POSTV-ის ტექსტის დაფარვაა {share}.")
_entry(
    "limits.labels",
    "Topic labels were reviewed by a person, and the model mislabelled {k} of {n} (D-062).",
    "თემების სახელები ადამიანმა გადაამოწმა; მოდელმა {n}-დან {k} არასწორად დაარქვა (D-062).",
)
_entry(
    "limits.georgian",
    "The Georgian text was checked with George's Georgian skills (FR-11a).",
    "ქართული ტექსტი შემოწმდა გიორგის ქართული უნარებით (FR-11a).",
)
_entry(
    "limits.counts",
    "Counts measure publications, so a statement repeated across outlets counts once per outlet.",
    "ციფრები პუბლიკაციებს ზომავს, ამიტომ რამდენიმე მედიასაშუალებაში გამეორებული განცხადება "
    "თითოეულში ცალ-ცალკე ითვლება.",
)

# --- method annex ---------------------------------------------------------------------------

_entry(
    "annex.pipeline",
    "The pipeline collects the channels' websites, keeps the articles with a body, cleans the text "
    "with rule a5-v3, embeds each publication, clusters the window with BERTopic and assigns each "
    "publication to a topic or to the outlier group. The topic names were proposed by a model and "
    "reviewed by a person. This report reads the stored run by id and makes no model call.",
    "პაიპლაინი აგროვებს არხების ვებგვერდებს, ინახავს ტექსტიან სტატიებს, ასუფთავებს ტექსტს a5-v3 "
    "წესით, თითოეულ პუბლიკაციას ვექტორად აქცევს, ფანჯარას BERTopic-ით აჯგუფებს და თითოეულ "
    "პუბლიკაციას თემას ან გამოკვეთილთა ჯგუფს მიაკუთვნებს. თემების სახელები მოდელმა შესთავაზა და "
    "ადამიანმა გადაამოწმა. ეს ანგარიში ინახულ რბენს id-ით კითხულობს და მოდელს არ იძახებს.",
)
_entry(
    "annex.run",
    "Run: {run_id} (read by id, never as the newest).",
    "რბენი: {run_id} (წაკითხულია id-ით და არა როგორც უახლესი).",
)
_entry("annex.method", "Method version: {method_version}.", "მეთოდის ვერსია: {method_version}.")
_entry(
    "annex.cleaning",
    "Text cleaning rule {rule}; frozen boilerplate list {path} (sha256 {sha}).",
    "ტექსტის გაწმენდის წესი {rule}; გაყინული სია {path} (sha256 {sha}).",
)
_entry(
    "annex.decisions",
    "Decisions cited: D-048, D-053, D-055, D-057, D-059, D-062, D-064.",
    "დასახელებული გადაწყვეტილებები: D-048, D-053, D-055, D-057, D-059, D-062, D-064.",
)
_entry("annex.reproduce", "Reproduce: {command}", "გამეორება: {command}")
_entry(
    "footer.template",
    "Run {run8} · window {start} to {end} · generated {date} · commit {sha7} · Atlas project — "
    "Ilia Chavchavadze Center",
    "რბენი {run8} · ფანჯარა {start} — {end} · შედგა {date} · commit {sha7} · Atlas project — "
    "Ilia Chavchavadze Center",
)

# --- banners (draft and FR-11a) -------------------------------------------------------------

_entry("draft.banner", "DRAFT — not for circulation", "DRAFT — not for circulation")
_entry("ka_banner.not_reviewed", "Georgian text not yet reviewed", "Georgian text not yet reviewed")
_entry(
    "ka_banner.changed", "Georgian text changed since review", "Georgian text changed since review"
)

# --- CSV headers (tables as data, FR-14) ----------------------------------------------------

for _key, _header in (
    ("csv.rank", "rank"),
    ("csv.topic_id", "topic_id"),
    ("csv.label_en", "label_en"),
    ("csv.label_ka", "label_ka"),
    ("csv.n", "n"),
    ("csv.pooled_share", "pooled_share"),
    ("csv.share_imedi", "share_imedi"),
    ("csv.share_rustavi2", "share_rustavi2"),
    ("csv.share_postv", "share_postv"),
    ("csv.share_gpb", "share_gpb"),
    ("csv.share_tvpirveli", "share_tvpirveli"),
    ("csv.share_formula", "share_formula"),
    ("csv.s_pro", "s_pro"),
    ("csv.s_opp", "s_opp"),
    ("csv.gap_pp", "gap_pp"),
    ("csv.ratio", "ratio"),
    ("csv.only", "only"),
    ("csv.split", "split"),
    ("csv.date", "date"),
    ("csv.pro", "pro_count"),
    ("csv.opp", "opp_count"),
    ("csv.source_id", "source_id"),
    ("csv.name_en", "name_en"),
    ("csv.leaning", "leaning"),
    ("csv.in_figures", "in_figures"),
    ("csv.n_stored", "n_stored"),
    ("csv.n_with_body", "n_with_body"),
    ("csv.n_modelled", "n_modelled"),
    ("csv.n_outliers", "n_outliers"),
    ("csv.body_coverage", "body_coverage"),
    ("csv.exclusion", "exclusion"),
    ("csv.yes", "yes"),
    ("csv.no", "no"),
    ("csv.other_topics", "other topics"),
    ("csv.not_assigned", "not assigned to any topic"),
):
    _entry(_key, _header, _header)

STRING_TABLE_EN: dict[str, str] = {key: entry["en"] for key, entry in STRING_TABLE.items()}
STRING_TABLE_KA: dict[str, str] = {key: entry["ka"] for key, entry in STRING_TABLE.items()}


def missing_ka_keys(table: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """Return every key of the string table with no non-empty ``ka`` entry (FR-11).

    Args:
        table: ``key -> ka`` to check; defaults to :data:`STRING_TABLE_KA`.

    Returns:
        The missing keys in table order; empty when the Georgian column is complete.
    """
    source = STRING_TABLE_KA if table is None else table
    return tuple(key for key in STRING_TABLE if not str(source.get(key, "")).strip())
