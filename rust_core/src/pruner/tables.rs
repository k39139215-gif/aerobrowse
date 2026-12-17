use super::SemanticPruner;
use ego_tree::NodeId;
use scraper::{node::Node, ElementRef};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Table {
    caption: String,
    rows: Vec<Vec<Cell>>,
    parent_table: Option<usize>,
    parent_cell: Option<Position>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
struct Cell {
    text: String,
    header: bool,
    id: Option<String>,
    scope: Option<String>,
    headers: Vec<String>,
    resolved_headers: Vec<ResolvedHeader>,
    nested_tables: Vec<usize>,
    rowspan: String,
    colspan: String,
    position: Position,
    inferred_headers: Vec<InferredHeader>,
    header_inference_limited: bool,
}

#[derive(Debug, Clone, Copy, Default, Serialize, Deserialize)]
struct Position {
    row: usize,
    column: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
struct ResolvedHeader {
    id: String,
    text: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
struct InferredHeader {
    text: String,
    row: usize,
    column: usize,
    scope: String,
}

struct Header {
    text: String,
    row: usize,
    column: usize,
    end_column: usize,
    end_row: usize,
    scope: String,
    group: Option<NodeId>,
}

fn owner(element: ElementRef<'_>, names: &[&str]) -> Option<NodeId> {
    element
        .ancestors()
        .filter_map(ElementRef::wrap)
        .find(|parent| names.contains(&parent.value().name()))
        .map(|parent| parent.id())
}

fn text(element: ElementRef<'_>, table: NodeId) -> String {
    let mut parts = Vec::new();
    for node in element.descendants() {
        let Node::Text(value) = node.value() else {
            continue;
        };
        let value = value.trim();
        if value.is_empty() {
            continue;
        }
        let mut included = false;
        for parent in node.ancestors().filter_map(ElementRef::wrap) {
            let name = parent.value().name();
            if !SemanticPruner::included(parent) || matches!(name, "input" | "textarea" | "select")
            {
                break;
            }
            if name == "table" {
                included = parent.id() == table;
                break;
            }
        }
        if included {
            parts.push(value.to_string());
        }
    }
    parts.join(" ")
}

fn span(raw: &str, maximum: usize) -> usize {
    raw.trim().parse::<usize>().unwrap_or(1).clamp(1, maximum)
}

fn applies(
    header: &Header,
    row: usize,
    column: usize,
    width: usize,
    group: Option<NodeId>,
) -> bool {
    let horizontal = header.column < column + width && header.end_column > column;
    let left = header.column < column;
    match header.scope.as_str() {
        "col" | "colgroup" => header.row < row && horizontal,
        "row" => header.row <= row && row < header.end_row && left,
        "rowgroup" => header.group == group && header.row <= row && left,
        "" => (header.row < row && horizontal) || (header.row == row && left),
        _ => false,
    }
}

fn associate(rows: &mut [Vec<Cell>], groups: &[Option<NodeId>]) {
    let mut active: Vec<(usize, usize, usize)> = Vec::new();
    let mut headers = Vec::new();
    let mut associations = 0usize;
    for (row, cells) in rows.iter_mut().enumerate() {
        if row > 0 && groups[row] != groups[row - 1] {
            active.clear();
        }
        active.retain(|(_, _, end)| *end > row);
        let mut column = 0;
        for cell in cells {
            let width = span(&cell.colspan, 1000);
            let height = span(&cell.rowspan, 65534);
            while let Some(end) = active
                .iter()
                .filter(|(start, end, _)| *start < column + width && *end > column)
                .map(|(_, end, _)| *end)
                .max()
            {
                column = end;
            }
            cell.position = Position { row, column };
            if cell.headers.is_empty() {
                for header in &headers {
                    associations += 1;
                    if associations > 100_000 {
                        cell.header_inference_limited = true;
                        break;
                    }
                    if applies(header, row, column, width, groups[row]) {
                        cell.inferred_headers.push(InferredHeader {
                            text: header.text.clone(),
                            row: header.row,
                            column: header.column,
                            scope: if header.scope.is_empty() {
                                "auto".into()
                            } else {
                                header.scope.clone()
                            },
                        });
                    }
                }
            }
            if cell.header {
                headers.push(Header {
                    text: cell.text.clone(),
                    row,
                    column,
                    end_column: column + width,
                    end_row: row + height,
                    scope: cell.scope.clone().unwrap_or_default(),
                    group: groups[row],
                });
            }
            if height > 1 {
                active.push((column, column + width, row + height));
            }
            column += width;
        }
    }
}

pub(super) fn extract(candidates: &[ElementRef<'_>]) -> Vec<Table> {
    let elements: Vec<_> = candidates
        .iter()
        .copied()
        .filter(|node| node.value().name() == "table")
        .collect();
    let indexes: HashMap<_, _> = elements
        .iter()
        .enumerate()
        .map(|(index, node)| (node.id(), index))
        .collect();
    let mut locations = HashMap::new();
    let mut tables = Vec::new();
    for table in &elements {
        let owned: Vec<_> = table
            .descendants()
            .filter_map(ElementRef::wrap)
            .filter(|node| {
                owner(*node, &["table"]) == Some(table.id()) && SemanticPruner::included(*node)
            })
            .collect();
        let own_headers: HashMap<_, _> = owned
            .iter()
            .filter(|node| node.value().name() == "th")
            .filter_map(|node| {
                node.value()
                    .attr("id")
                    .map(|id| (id.to_string(), text(*node, table.id())))
            })
            .collect();
        let mut rows = Vec::new();
        let mut groups = Vec::new();
        for row in owned.iter().filter(|node| node.value().name() == "tr") {
            groups.push(owner(*row, &["thead", "tbody", "tfoot"]));
            let mut cells = Vec::new();
            for cell in row.children().filter_map(ElementRef::wrap).filter(|node| {
                matches!(node.value().name(), "td" | "th") && SemanticPruner::included(*node)
            }) {
                let value = cell.value();
                locations.insert(
                    cell.id(),
                    Position {
                        row: rows.len(),
                        column: cells.len(),
                    },
                );
                let headers: Vec<_> = value
                    .attr("headers")
                    .unwrap_or("")
                    .split_whitespace()
                    .map(str::to_string)
                    .collect();
                let resolved_headers = headers
                    .iter()
                    .filter_map(|id| {
                        own_headers.get(id).map(|text| ResolvedHeader {
                            id: id.clone(),
                            text: text.clone(),
                        })
                    })
                    .collect();
                let nested_tables = cell
                    .descendants()
                    .filter_map(ElementRef::wrap)
                    .filter(|node| {
                        node.value().name() == "table"
                            && owner(*node, &["table"]) == Some(table.id())
                    })
                    .filter_map(|node| indexes.get(&node.id()).copied())
                    .collect();
                cells.push(Cell {
                    text: text(cell, table.id()),
                    header: value.name() == "th",
                    id: value.attr("id").map(str::to_string),
                    scope: value.attr("scope").map(str::to_string),
                    headers,
                    resolved_headers,
                    nested_tables,
                    rowspan: value.attr("rowspan").unwrap_or("1").to_string(),
                    colspan: value.attr("colspan").unwrap_or("1").to_string(),
                    position: Position::default(),
                    inferred_headers: Vec::new(),
                    header_inference_limited: false,
                });
            }
            rows.push(cells);
        }
        associate(&mut rows, &groups);
        let parent_table = owner(*table, &["table"]).and_then(|id| indexes.get(&id).copied());
        let parent_cell = owner(*table, &["td", "th"]).and_then(|id| locations.get(&id).copied());
        tables.push(Table {
            caption: table
                .children()
                .filter_map(ElementRef::wrap)
                .find(|node| node.value().name() == "caption" && SemanticPruner::included(*node))
                .map(|node| text(node, table.id()))
                .unwrap_or_default(),
            rows,
            parent_table,
            parent_cell,
        });
    }
    tables
}
