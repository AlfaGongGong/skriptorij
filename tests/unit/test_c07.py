"""C07: upute za AI."""
from core import prompts


def test_prethodni_odlomak_bez_oznaka():
    p = prompts.get_prevodilac_prompt({}, "", '<p class="x">Stari kraj.</p>')
    assert "Stari kraj." in p and 'class="x"' not in p
    assert "— početak —" in prompts.get_prevodilac_prompt({}, "", "<p></p>")


def test_hrvatski_oblici_i_poliranje():
    assert "Tri tačke" not in prompts.PREVODILAC_TEMPLATE
    assert "nepravilnosti i suptilne" not in prompts.POLISH_TEMPLATE
    assert prompts.get_polish_prompt({}, "naracija")
    assert "{{" not in prompts.KOREKTOR_TEMPLATE
