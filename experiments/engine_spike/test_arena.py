import pytest

from experiments.engine_spike.arena import Arena


def test_round_trip_preserves_text_attributes_and_raw_script():
    source = '<main><p title="a&amp;b">Visible &lt;text&gt;</p><span hidden>secret</span><script>globalThis.x="<main>"</script></main>'
    arena = Arena.parse(source)
    serialized = arena.serialize()
    assert 'title="a&amp;b"' in serialized
    assert "Visible &lt;text&gt;" in serialized
    assert "<span hidden>secret</span>" in serialized
    assert '<script>globalThis.x="<main>"</script>' in serialized
    assert Arena.parse(serialized).serialize() == serialized


def test_node_limit_fails_explicitly():
    with pytest.raises(ValueError, match="node limit"):
        Arena.parse("<p>a</p><p>b</p>", max_nodes=3)
