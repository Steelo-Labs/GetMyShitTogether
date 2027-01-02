"""What is there more than once in the pages of Django. Django itself draws each page before and after, and nothing but the space between may differ."""

import re

import pytest

from gmst import once_page

CELL = """        <td>
            <div class="flex justify-end items-center">
                {{{{ {0}.count|default:"none" }}}}
                <span class="text-xs rf min-w-48">
                    ({{{{ {0}.count|add:{1} }}}})
                </span>
            </div>
            <!-- the end of a cell that is long enough -->
        </td>"""
TABLES = (
    "<table>\n{% for bed in beds %}\n    <tr>\n"
    + CELL.format("bed", "more.beds")
    + "\n    </tr>\n{% endfor %}\n{% for pot in pots %}\n    <tr><b>{{ pot.name }}</b>\n"
    + CELL.format("pot", "more.pots")
    + "\n    </tr>\n{% endfor %}\n</table>\n"
)


class Photo:
    """What Django makes of a field for a file: to ask for its address is an error when there is none."""

    def __init__(self, name):
        self.name = name

    def __bool__(self):
        return bool(self.name)

    @property
    def url(self):
        if not self.name:
            raise ValueError("no file")
        return "/" + self.name


HAS = {
    "rose": {"photo": Photo("rose.png"), "none": None},
    "weed": {"photo": Photo("")},
    "beds": [{"count": 3, "name": "a"}, {"count": 4, "name": "b"}],
    "pots": [{"count": 5, "name": "<c>"}],
    "more": {"beds": 1, "pots": 2},
}


def drawn(pages, name):
    django = pytest.importorskip("django")
    from django.conf import settings
    from django.template import Context, Engine

    if not settings.configured:
        memory = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
        settings.configure(USE_I18N=False, CACHES=memory)
        django.setup()
    engine = Engine(
        loaders=[("django.template.loaders.locmem.Loader", {p.split("templates/", 1)[1]: t for p, t in pages.items()})],
        libraries={
            "cache": "django.templatetags.cache",
            "static": "django.templatetags.static",
            "humanize": "django.contrib.humanize.templatetags.humanize",
        },
    )
    return re.sub(r"\s+", "", engine.get_template(name).render(Context(HAS)))


def made(pages, tags=None):
    new, done = once_page.merge(pages, tags or {})
    for p in pages:
        name = p.split("templates/", 1)[1]
        assert drawn(pages | new, name) == drawn(pages, name)
    return new, done


def test_a_part_becomes_a_page_that_gets_what_differs():
    new, done = made({"garden/templates/garden/beds.html": TABLES})
    [one] = done
    assert one["name"] == "garden/templates/garden/beds_count_value_part.html" and [n for _, n in one["at"]] == [4, 17]
    text = new["garden/templates/garden/beds.html"]
    assert "        {% include 'garden/beds_count_value_part.html' with count=bed.count value=more.beds %}\n" in text, (
        text
    )
    assert new[one["name"]].startswith('<td>\n    <div class="flex') and "{{ count|add:value }}" in new[one["name"]]


def test_it_goes_to_the_others_of_its_kind_and_works_over_pages():
    head = "{% load humanize static %}\n"
    cell = CELL.replace('default:"none"', "intcomma")
    pages = {
        "garden/templates/garden/pages/beds.html": head
        + "{% for bed in beds %}\n"
        + cell.format("bed", "1")
        + "\n{% endfor %}\n",
        "garden/templates/garden/pages/pots.html": head
        + "{% for pot in pots %}\n"
        + cell.format("pot", "1")
        + "\n{% endfor %}\n",
        "garden/templates/garden/includes/foot.html": "<p>foot</p>\n",
    }
    new, [one] = made(pages)
    assert one["name"].startswith("garden/templates/garden/includes/") and new[one["name"]].startswith(
        "{% load humanize %}\n"
    )


def test_a_name_that_the_part_makes_itself_can_be_another_one():
    row = '{{% for {0} in {1} %}}\n    <li class="one two three four five">\n        <b class="a name">{{{{ {0}.name }}}}</b>\n        <i class="a count">{{{{ {0}.count }}}}</i>\n        <u>{{{{ more.beds }}}}</u>\n        <s>and so on</s>\n    </li>\n{{% empty %}}\n    <li>nothing</li>\n{{% endfor %}}\n'
    new, [one] = made(
        {
            "templates/a.html": "<ul>\n"
            + row.format("bed", "beds")
            + "</ul>\n<ol>\n"
            + row.format("pot", "pots")
            + "</ol>\n"
        }
    )
    assert "{% for bed in items %}" in new[one["name"]] and "with items=pots" in new["templates/a.html"]


@pytest.mark.parametrize(
    "line",
    [
        "{% cycle 'a' 'b' %}",
        "{% block WHAT %}{% endblock %}",
        "<b>WHAT</b>",
        "<pre>\n a\n</pre>",
        "{% with n=1 %}{% url 'x' as WHAT %}{% endwith %}{{ WHAT }}",
        "{% if more %}<div>{% else %}<p>{% endif %}",
        "<div>",
        "{% include './x.html' %}",
    ],
)
def test_what_could_be_something_else_there_stays(line):
    """What lies around the line can still become one page."""
    part = CELL.replace("<!-- the end of a cell that is long enough -->", line.replace("{", "{{").replace("}", "}}"))
    text = f"{part.format('beds', 1).replace('WHAT', 'a')}\n<hr>\n{part.format('pots', 1).replace('WHAT', 'b')}\n{{{{ a }}}}{{{{ b }}}}\n"
    new, _ = once_page.merge({"templates/a.html": text}, {})
    first = line.split("\n")[0]
    after = new.get("templates/a.html", text)
    assert after.count(first.replace("WHAT", "a")) + after.count(first.replace("WHAT", "b")) * ("WHAT" in first) == 2, (
        after
    )


@pytest.mark.parametrize(
    "line, other, same",
    [
        ("{% cache 500 beds %}<i>{{ beds.0.name }}</i>{% endcache %}", "pots", False),
        ("{% if rose.photo %}<img src='{{ rose.photo.url }}'>{% endif %}", "weed", True),
        ("{% if rose.photo and rose.photo.url %}<b>one</b>{% endif %}", "weed", True),
        ("{% if beds.9 %}<i>{{ more.pots }}</i>{% else %}{{ rose.photo.url }}{% endif %}", "", True),
        ("{% if rose.nothing is None %}<b>none</b>{% endif %}", "weed", False),
        ("{% if rose.nothing == '' %}<b>none</b>{% endif %}", "weed", False),
        ("{% if rose.nothing <= weed.nothing %}<b>less</b>{% endif %}", "pots", False),
        ("{% if beds|length > 1 %}<b>many</b>{% endif %}", "pots", True),
        ("{% if beds.0.count != 3 %}<b>not three</b>{% endif %}", "pots", True),
        ("{% autoescape on %}{{ pots.0.name }}{% endautoescape %}", "off", False),
        ("{% templatetag openblock %}", "closeblock", False),
    ],
)
def test_another_name_means_what_it_meant_or_the_line_stays(line, other, same):
    """Drawn by Django before and after. same: whether the line can go along."""
    first = re.search(r"cache 500 (\w+)|autoescape (\w+)|templatetag (\w+)|(?:if )(\w+)", line)
    word = next(x for x in first.groups() if x)
    rest = CELL.format("more", 1).replace("<!--", "%s\n            <!--")
    text = (
        "{% load cache %}\n" + rest % line + "\n<hr>\n" + rest % (line.replace(word, other) if other else line) + "\n"
    )
    new, done = made({"templates/a.html": text})
    after = new.get("templates/a.html", text)
    assert (line not in after) == same and (done or not same), after


def test_pages_of_somebody_else_stay():
    assert once_page.merge({"site/beds.html": TABLES}, {}) == ({}, [])
    assert once_page.merge({"templates/beds.html": TABLES}, {}, lambda path: True) == ({}, [])
