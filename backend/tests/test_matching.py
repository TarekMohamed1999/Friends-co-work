"""BOQ line -> template candidates by description: pure logic on synthetic templates (port of the hub's tests, without the rate rules)."""

from app.agents.departments.tender.matching import TemplateMatcher, unit_uoms


def template(name, uom="Cubic Meter", description=None, category=None):
    return {"name": name, "template_name": name, "uom": uom, "category": category, "description": description or name}


TEMPLATES = [
    template("حفر للأساسات في جميع أنواع التربة حتى عمق 2.5 م"),
    template("ردم برمال نظيفة موردة من خارج الموقع"),
    template("خرسانة مسلحة جاهزة للأساسات"),
    template("خرسانة مسلحة جاهزة لحوائط القص والكور"),
    template("انترلوك سمك 6 سم للأرصفة", "SQ-Meter"),
    template("انترلوك سمك 8 سم للأرصفة", "SQ-Meter"),
    template("باب حديد (ب1) 2.00×2.20 م ضلفتين", "Each"),
    template("باب حديد (ب1) 1.00×2.20 م", "Each"),
]
M = TemplateMatcher.from_rows(TEMPLATES)


def test_units_map_to_erp_uoms():
    assert unit_uoms("م2") == ("SQ-Meter",) and unit_uoms("م.ط")[0] == "Meter - L" and unit_uoms("عدد") == ("Each",)


def test_measurement_phrase_and_spelling_do_not_stop_a_match():
    r = M.match("1.1", "بالمتر المكعب : حفر للاساسات في جميع انواع التربه ما عدا الصخرية", "م3")
    assert r.status == "match" and r.candidates[0].template_name.startswith("حفر للأساسات") and not r.ambiguous


def test_a_different_size_is_never_a_clear_match():
    r = M.match("2.1", "انترلوك سمك 6 سم للأرصفة", "م2")
    assert r.candidates[0].template_name == "انترلوك سمك 6 سم للأرصفة" and r.status == "match"
    r = M.match("2.2", "انترلوك سمك 10 سم للأرصفة", "م2")
    assert r.status != "match" and any("size" in p for p in r.problems)


def test_a_unit_that_differs_lowers_the_score():
    same = M.match("3", "ردم برمال نظيفة", "م3").candidates[0]
    other = M.match("3", "ردم برمال نظيفة", "عدد").candidates[0]
    assert other.score < same.score and any("unit differs" in x for x in other.reasons)


def test_sub_item_uses_its_own_words_and_the_parents_head():
    r = M.match("3.1.ب", "ب لزوم حوائط القص", "م3", parent_text="خرسانة مسلحة جاهزة")
    assert r.candidates[0].template_name == "خرسانة مسلحة جاهزة لحوائط القص والكور"


def test_two_templates_that_fit_equally_are_ambiguous_so_the_agent_asks():
    twins = TemplateMatcher.from_rows([template("توريد وتركيب باب خشب موسكي مقاس 90×210", "Each"), template("توريد وتركيب باب خشب موسكي مقاس 90×210 سم", "Each"),
                                       template("ردم", "Cubic Meter")])
    r = twins.match("4", "توريد وتركيب باب خشب موسكي مقاس 90×210", "عدد")
    assert r.status in ("match", "check")
    r2 = TemplateMatcher.from_rows([template("خرسانة عادية للأساسات"), template("خرسانة عادية للأرضيات"), template("ردم")]).match("5", "خرسانة عادية", "م3")
    assert r2.ambiguous and len(r2.candidates) >= 2


def test_no_template_is_none_and_search_finds_by_text():
    assert M.match("9", "دهان واجهات بالبوية البلاستيك", "م2").status == "none"
    assert M.search("ردم رمال")[0].name.startswith("ردم")
