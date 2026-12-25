//! Exact cl100k ranks for the two strings about to be encoded.
use rustc_hash::FxHashMap;
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::sync::{Arc, Mutex, OnceLock};
use tiktoken_rs::CoreBPE;

// Bound trie scanning per UTF-8 input. If either exceeds this, use the full encoder.
const MAX_BYTES: usize = 256 * 1024;
// Share one backing allocation across checksum verification and trie lookups.
static INDEX: &[u8] = include_bytes!("../../../aerobrowse/vocabulary.bin");
const METADATA: &str = include_str!("../../../aerobrowse/vocabulary.json");
const MANIFEST: &str = include_str!("../../../aerobrowse/token_data/manifest.json");
// This pins both the index and manifest digests in vocabulary.json.
const METADATA_SHA256: &str = "2e51632b73af7f14bb846d5b1c72082fda82ed7c0f3706c910da8587345268ec";

#[derive(Deserialize)]
struct Metadata {
    bytes: usize,
    sha256: String,
    manifest: String,
}

#[derive(Deserialize)]
struct Manifest {
    cl100k_base: Config,
}

#[derive(Deserialize)]
struct Config {
    pat_str: String,
    special_tokens: FxHashMap<String, u32>,
}

fn verified_config(index: &[u8], metadata: &str, manifest: &str) -> Option<Config> {
    // Git may check out the two text files with CRLF on Windows.
    let metadata = metadata.replace("\r\n", "\n");
    let manifest = manifest.replace("\r\n", "\n");
    let digest = |data: &[u8]| -> String {
        Sha256::digest(data)
            .iter()
            .map(|b| format!("{b:02x}"))
            .collect()
    };
    if digest(metadata.as_bytes()) != METADATA_SHA256 {
        return None;
    }
    let meta: Metadata = serde_json::from_str(&metadata).ok()?;
    if index.len() != meta.bytes
        || digest(index) != meta.sha256
        || digest(manifest.as_bytes()) != meta.manifest
    {
        return None;
    }
    Some(
        serde_json::from_str::<Manifest>(&manifest)
            .ok()?
            .cl100k_base,
    )
}

// Each double-array trie node stores its parent, rank + 1 (zero if absent),
// and base offset of its children, all little-endian u32s.
fn word(node: usize, field: usize) -> Option<u32> {
    let start = node * 12 + field * 4;
    Some(u32::from_le_bytes(
        INDEX.get(start..start + 4)?.try_into().ok()?,
    ))
}

impl Config {
    fn build(&self, html: &str, markdown: &str) -> Option<CoreBPE> {
        let first = word(1, 2)? as usize;
        let mut ranks = FxHashMap::default();
        for byte in 0..=u8::MAX {
            let rank = word(first + usize::from(byte), 1)?.checked_sub(1)?;
            ranks.insert(vec![byte], rank);
        }
        // Every candidate BPE merge is a contiguous byte substring. Include
        // matches starting inside UTF-8 code points as well as at boundaries.
        for buf in [html.as_bytes(), markdown.as_bytes()] {
            for (begin, &byte) in buf.iter().enumerate() {
                let mut state = first + usize::from(byte);
                for (end, &next) in buf.iter().enumerate().skip(begin + 1) {
                    let base = word(state, 2)? as usize;
                    if base == 0 {
                        break;
                    }
                    let child = base + usize::from(next);
                    if word(child, 0) != Some(state as u32) {
                        break;
                    }
                    state = child;
                    if let Some(rank) = word(state, 1)?.checked_sub(1) {
                        let piece = &buf[begin..=end];
                        if !ranks.contains_key(piece) {
                            ranks.insert(piece.to_vec(), rank);
                        }
                    }
                }
            }
        }
        CoreBPE::new(ranks, self.special_tokens.clone(), &self.pat_str).ok()
    }
}

struct Cached {
    key: [[u8; 32]; 2],
    encoder: Arc<CoreBPE>,
}

#[derive(Default)]
pub(crate) struct Session {
    config: OnceLock<Option<Config>>,
    last: Mutex<Option<Cached>>,
}

impl Session {
    pub(super) fn encoder(&self, html: &str, markdown: &str) -> Option<Arc<CoreBPE>> {
        if html.len() > MAX_BYTES || markdown.len() > MAX_BYTES {
            return None;
        }
        let config = self
            .config
            .get_or_init(|| verified_config(INDEX, METADATA, MANIFEST))
            .as_ref()?;
        // Keep one encoder per session. Never retain the source documents or skip encoding.
        let key = [html, markdown].map(|text| Sha256::digest(text.as_bytes()).into());
        let mut last = self.last.lock().ok()?;
        if let Some(hit) = last.as_ref().filter(|entry| entry.key == key) {
            return Some(Arc::clone(&hit.encoder));
        }
        let encoder = Arc::new(config.build(html, markdown)?);
        *last = Some(Cached {
            key,
            encoder: Arc::clone(&encoder),
        });
        Some(encoder)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::tokenizer::{TokenCounter, Tokenizer, TOKENIZER};

    #[test]
    fn reduced_encoder_matches_full_ids_for_both_inputs() {
        let session = Session::default();
        let full = TOKENIZER.get().unwrap();
        for (html, markdown) in [
            ("", ""),
            (
                "<h1>42 &amp; 17</h1>\r\n",
                "# 42 & 17\n\n[link](https://example.org/a)",
            ),
            ("<p>नमस्ते 世界 🧑🏽‍💻</p>", "👨‍👩‍👧‍👦 café cafe\u{301} العربية 한글"),
            (
                "<|endoftext|> <|fim_prefix|>",
                "<|fim_middle|><|fim_suffix|><|endofprompt|>",
            ),
            ("123456789\t\n\r\n  ", "don't I'LL naïve \0 \u{ffff}"),
        ] {
            let small = session.encoder(html, markdown).unwrap();
            for text in [html, markdown] {
                assert_eq!(small.encode_ordinary(text), full.encode_ordinary(text));
            }
        }
    }

    #[test]
    fn cache_requires_both_html_and_markdown_to_match() {
        let session = Session::default();
        let first = session.encoder("abc", "def").unwrap();
        assert!(Arc::ptr_eq(&first, &session.encoder("abc", "def").unwrap()));
        let other = session.encoder("abc", "unrelated word").unwrap();
        assert!(!Arc::ptr_eq(&first, &other));
        let changed = session.encoder("xyz", "unrelated word").unwrap();
        assert!(!Arc::ptr_eq(&other, &changed));
        assert!(!Arc::ptr_eq(
            &first,
            &session.encoder("abc", "def").unwrap()
        ));
    }

    #[test]
    fn larger_documents_match_full_ids_through_256_kib() {
        let session = Session::default();
        let full = TOKENIZER.get().unwrap();
        let html = format!("{}!", "<p>x</p>".repeat(1024));
        let markdown = "東京 📦 42!\n".repeat(16 * 1024);
        assert_eq!(html.len(), 8193);
        assert_eq!(markdown.len(), 256 * 1024);
        let indexed = session.encoder(&html, &markdown).unwrap();
        for text in [&html, &markdown] {
            assert_eq!(indexed.encode_ordinary(text), full.encode_ordinary(text));
        }
    }

    #[test]
    fn limit_is_per_utf8_input_and_full_initialization_is_lazy() {
        let counter = TokenCounter::indexed();
        let fallback = Tokenizer::new(|| tiktoken_rs::cl100k_base().map_err(|_| "failed".into()));
        let at_limit = "🌏 1!\n".repeat(256 * 1024 / 8);
        assert_eq!(at_limit.len(), 256 * 1024);
        let over = format!("{at_limit}x");
        let reference = TOKENIZER.get().unwrap();
        let n = reference.encode_ordinary(&at_limit).len();
        assert_eq!(
            counter
                .counts_with(&at_limit, &at_limit, &fallback)
                .unwrap(),
            (n, n)
        );
        assert!(fallback.value.get().is_none());
        for (html, markdown) in [(over.as_str(), "ok"), ("ok", over.as_str())] {
            assert!(Session::default().encoder(html, markdown).is_none());
            assert_eq!(
                counter.counts_with(html, markdown, &fallback).unwrap(),
                (
                    reference.encode_ordinary(html).len(),
                    reference.encode_ordinary(markdown).len(),
                )
            );
            assert!(fallback.value.get().is_some());
        }
    }

    #[test]
    fn corrupt_index_is_rejected_and_falls_back_to_exact_counts() {
        let mut corrupt = INDEX.to_vec();
        corrupt[20] ^= 1;
        for bytes in [&corrupt[..], &INDEX[..INDEX.len() - 1]] {
            let checked = verified_config(bytes, METADATA, MANIFEST);
            assert!(checked.is_none());
            let counter = TokenCounter::Indexed(Session {
                config: OnceLock::from(checked),
                ..Session::default()
            });
            let pair = ("<p>真实 🏔</p>", "真实 🏔");
            assert_eq!(
                counter.counts(pair.0, pair.1).unwrap(),
                TokenCounter::Full.counts(pair.0, pair.1).unwrap()
            );
            let failed = Tokenizer::new(|| Err("failed".into()));
            assert_eq!(
                counter.counts_with(pair.0, pair.1, &failed).unwrap_err(),
                "TOKENIZER_ERROR"
            );
        }
    }

    #[test]
    fn config_checks_both_text_files_and_accepts_windows_line_endings() {
        assert!(verified_config(INDEX, "{}", MANIFEST).is_none());
        assert!(verified_config(INDEX, METADATA, "{}").is_none());
        let crlf = |text: &str| text.replace("\r\n", "\n").replace('\n', "\r\n");
        assert!(verified_config(INDEX, &crlf(METADATA), &crlf(MANIFEST)).is_some());
    }
}
