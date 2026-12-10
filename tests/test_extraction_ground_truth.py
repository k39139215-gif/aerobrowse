"""Labelled extraction ground truth for tables, forms, lists and frames."""

from aerobrowse.pruner import SemanticPruner


def test_table_ground_truth_preserves_caption_grid_and_header_semantics():
    html = """
    <table>
      <caption>Quarterly balances</caption>
      <thead>
        <tr>
          <th id="region" scope="col" rowspan="2">Region</th>
          <th scope="colgroup" colspan="2">Quarterly</th>
        </tr>
        <tr><th id="q1" scope="col">Q1</th><th id="q2" scope="col">Q2</th></tr>
      </thead>
      <tbody>
        <tr>
          <th scope="row">North</th>
          <td headers="region q1">10</td>
          <td headers="region q2">12</td>
        </tr>
      </tbody>
    </table>
    """
    result = SemanticPruner().prune(html)
    tables = result["tables"]

    assert len(tables) == 1
    table = tables[0]
    assert table["caption"] == "Quarterly balances"
    assert [[cell["text"] for cell in row] for row in table["rows"]] == [
        ["Region", "Quarterly"],
        ["Q1", "Q2"],
        ["North", "10", "12"],
    ]
    assert table["rows"][0][0]["header"] is True
    assert table["rows"][0][0]["scope"] == "col"
    assert table["rows"][0][0]["rowspan"] == "2"
    assert table["rows"][0][1]["colspan"] == "2"
    assert table["rows"][2][0]["scope"] == "row"
    assert table["rows"][2][1]["headers"] == ["region", "q1"]
    assert table["rows"][2][2]["headers"] == ["region", "q2"]


def test_form_ground_truth_resolves_explicit_and_wrapping_labels_without_values():
    html = """
    <form>
      <label for="full_name">Full name</label>
      <input id="full_name" name="full_name" type="text" value="private-value" required>
      <label>Plan <select name="plan"><option value="basic">Basic</option></select></label>
      <label><input type="checkbox" name="accept_terms" required> Accept terms</label>
      <label>Notes <textarea name="notes">private-notes</textarea></label>
      <button type="submit">Submit</button>
    </form>
    """
    result = SemanticPruner().prune(html)
    actions = result["actions"]
    by_name = {action["name"]: action for action in actions}

    assert by_name["full_name"]["label"] == "Full name"
    assert by_name["plan"]["label"] == "Plan"
    assert by_name["accept_terms"]["label"] == "Accept terms"
    assert by_name["notes"]["label"] == "Notes"
    assert by_name["full_name"]["attributes"]["required"] is True
    assert by_name["accept_terms"]["attributes"]["required"] is True
    assert all(action["value"] is None for action in actions)
    assert "private-value" not in result["markdown"]
    assert "private-notes" not in result["markdown"]
    assert next(action for action in actions if action["tag"] == "button")[
        "label"
    ] == "Submit"


def test_nested_list_ground_truth_preserves_parent_child_order_and_depth():
    html = """
    <ul>
      <li>Parent item<ul><li>Nested child</li></ul></li>
      <li>Sibling item</li>
    </ul>
    """
    markdown = SemanticPruner().prune(html)["markdown"]
    bullets = [
        line for line in markdown.splitlines() if line.lstrip().startswith("- ")
    ]

    assert bullets == ["- Parent item", "  - Nested child", "- Sibling item"]


def test_iframe_ground_truth_marks_unavailable_content_without_leaking_query():
    html = (
        '<main><h1>Outer document</h1>'
        '<iframe title="Payment portal" '
        'src="https://payments.example/embed?access_token=secret"></iframe></main>'
    )
    result = SemanticPruner().prune(html, base_url="https://merchant.example")

    assert "Outer document" in result["markdown"]
    assert "Embedded content inaccessible: Payment portal" in result["markdown"]
    assert "https://payments.example/embed" in result["markdown"]
    assert "access_token" not in result["markdown"]
    assert "secret" not in result["markdown"]
    assert result["quality"]["embedded_content_inaccessible"] == 1
    assert "embedded_content" in result["quality"]["missing_content_indicators"]
