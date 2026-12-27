//! Count explicit markup independently of the repaired HTML5 extraction tree.

use html5ever::tendril::StrTendril;
use html5ever::tokenizer::states::RawKind::{Rawtext, Rcdata, ScriptData};
use html5ever::tokenizer::{BufferQueue, StartTag, Token, TokenSink, TokenSinkResult, Tokenizer};

use super::MAX_HTML_NODES;

struct Counter {
    nodes: usize,
    in_text: bool,
}

impl TokenSink for Counter {
    type Handle = ();

    fn process_token(&mut self, token: Token, _: u64) -> TokenSinkResult<()> {
        use Token::*;
        use TokenSinkResult::{Continue, RawData};

        match token {
            CharacterTokens(_) | NullCharacterToken => {
                if !self.in_text {
                    self.nodes += 1;
                    self.in_text = true;
                }
            }
            CommentToken(_) | DoctypeToken(_) => {
                self.nodes += 1;
                self.in_text = false;
            }
            TagToken(tag) => {
                self.in_text = false;
                if tag.kind == StartTag {
                    self.nodes += 1;
                    if !tag.self_closing {
                        match tag.name.as_ref() {
                            "script" => return RawData(ScriptData),
                            "style" | "xmp" | "iframe" | "noembed" | "noframes" => {
                                return RawData(Rawtext);
                            }
                            "textarea" | "title" => return RawData(Rcdata),
                            _ => {}
                        }
                    }
                }
            }
            ParseError(_) | EOFToken => {}
        }
        Continue
    }
}

pub(super) fn count(html: &str) -> Result<usize, String> {
    let counter = Counter {
        nodes: 1, // Document root in the Python response metric.
        in_text: false,
    };
    let mut tokenizer = Tokenizer::new(counter, Default::default());
    let mut input = BufferQueue::default();
    input.push_back(StrTendril::from(html));
    let _ = tokenizer.feed(&mut input);
    tokenizer.end();
    let nodes = tokenizer.sink.nodes;
    if nodes > MAX_HTML_NODES {
        return Err("HTML_LIMIT_EXCEEDED".into());
    }
    Ok(nodes)
}
