//! All HTTP responses are served by owned loopback listeners.
use super::*;
use reqwest::header::{HeaderMap, CONTENT_ENCODING};
use tokio::io::BufReader;
use tokio::net::{TcpListener, TcpStream};

fn compress(encoding: ContentEncoding, body: &[u8]) -> Vec<u8> {
    let mut bytes = Vec::new();
    match encoding {
        ContentEncoding::Gzip => {
            flate2::read::GzEncoder::new(body, flate2::Compression::fast()).read_to_end(&mut bytes)
        }
        ContentEncoding::Brotli => {
            brotli::CompressorReader::new(body, 4096, 1, 20).read_to_end(&mut bytes)
        }
        ContentEncoding::Identity => unreachable!(),
    }
    .unwrap();
    bytes
}

#[test]
fn only_single_supported_codings_are_accepted_case_insensitively() {
    let mut headers = HeaderMap::new();
    let encoding = ContentEncoding::from_headers;
    assert_eq!(encoding(&headers), Ok(ContentEncoding::Identity));
    for (value, expected) in [
        ("IdEnTiTy", ContentEncoding::Identity),
        ("GZip", ContentEncoding::Gzip),
        ("BR", ContentEncoding::Brotli),
    ] {
        headers.insert(CONTENT_ENCODING, value.parse().unwrap());
        assert_eq!(encoding(&headers), Ok(expected));
    }
    headers.append(CONTENT_ENCODING, "gzip".parse().unwrap());
    assert_eq!(encoding(&headers), Err("UNSUPPORTED_ENCODING"));
    for value in ["", "deflate", "gzip, br", "identity,gzip", "unknown"] {
        headers.insert(CONTENT_ENCODING, value.parse().unwrap());
        assert_eq!(encoding(&headers), Err("UNSUPPORTED_ENCODING"), "{value}");
    }
}

#[test]
fn highly_compressible_bodies_obey_the_exact_decoded_limit() {
    let body = vec![b'x'; MAX_BYTES + 1];
    for encoding in [ContentEncoding::Gzip, ContentEncoding::Brotli] {
        let exact = compress(encoding, &body[..MAX_BYTES]);
        let decoded = encoding.decode(exact).unwrap();
        assert_eq!(decoded.len(), MAX_BYTES);
        assert!(decoded.iter().all(|&b| b == b'x'));
        let bomb = compress(encoding, &body);
        assert!(bomb.len() < MAX_BYTES / 100);
        assert_eq!(encoding.decode(bomb).unwrap_err(), "RESPONSE_TOO_LARGE");
    }
}

#[test]
fn brotli_rejects_the_nonstandard_large_window_extension() {
    // libbrotlienc, BROTLI_PARAM_LARGE_WINDOW = 1, LGWIN = 25, quality 5.
    let wire = b"\x11\x19\x06\x00\x02test\x03";
    assert_eq!(
        ContentEncoding::Brotli.decode(wire.to_vec()).unwrap_err(),
        "INVALID_RESPONSE"
    );
}

#[test]
fn gzip_members_share_one_limit_and_require_valid_trailers() {
    let gzip = ContentEncoding::Gzip;
    let mut wire = compress(gzip, &vec![b'a'; MAX_BYTES]);
    let mut corrupt = wire.clone();
    let crc = corrupt.len() - 8;
    corrupt[crc] ^= 1;
    assert_eq!(gzip.decode(corrupt).unwrap_err(), "INVALID_RESPONSE");
    wire.extend(compress(gzip, b"b"));
    assert_eq!(gzip.decode(wire).unwrap_err(), "RESPONSE_TOO_LARGE");
}

#[test]
fn malformed_truncated_and_trailing_data_never_yield_partial_html() {
    for encoding in [ContentEncoding::Gzip, ContentEncoding::Brotli] {
        let mut wire = compress(encoding, b"<h1>Do not return partial output</h1>");
        let truncated = wire[..wire.len() - 1].to_vec();
        wire.push(0xff);
        for invalid in [Vec::new(), vec![0xff; 8], truncated, wire] {
            assert_eq!(encoding.decode(invalid).unwrap_err(), "INVALID_RESPONSE");
        }
    }
}

fn loopback_engine() -> TurboEngine {
    TurboEngine {
        allowed: vec!["127.0.0.1/32".parse().unwrap()],
        ..TurboEngine::default()
    }
}

async fn accept_page(listener: &TcpListener) -> TcpStream {
    let mut stream = BufReader::new(listener.accept().await.unwrap().0);
    let mut request = String::new();
    while !request.ends_with("\r\n\r\n") {
        assert!(stream.read_line(&mut request).await.unwrap() > 0);
    }
    assert!(request
        .lines()
        .any(|line| line.eq_ignore_ascii_case("accept-encoding: gzip, br")));
    stream.into_inner()
}

#[tokio::test]
async fn compressed_wire_limit_applies_with_and_without_content_length() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://{}/", listener.local_addr().unwrap());
    let engine = loopback_engine();
    for declared in [true, false] {
        let server = async {
            let mut stream = accept_page(&listener).await;
            let length = if declared {
                format!("Content-Length: {}\r\n", MAX_BYTES + 1)
            } else {
                String::new()
            };
            let headers = format!(
                "HTTP/1.1 200 OK\r\nContent-Encoding: gzip\r\n{length}Connection: close\r\n\r\n"
            );
            stream.write_all(headers.as_bytes()).await.unwrap();
            if !declared {
                stream.write_all(&vec![0; MAX_BYTES + 1]).await.unwrap();
            }
        };
        let (page, _) = tokio::join!(engine.fetch_markdown(&url, false), server);
        assert_eq!(page.err().as_deref(), Some("RESPONSE_TOO_LARGE"));
    }
}

#[tokio::test]
async fn markdown_and_structured_fetch_decode_negotiated_pages() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://{}/", listener.local_addr().unwrap());
    let engine = loopback_engine();
    let html = "<h1>Résumé 東京</h1>";
    let server = async {
        for (coding, encoding) in [
            ("gzip", ContentEncoding::Gzip),
            ("br", ContentEncoding::Brotli),
        ] {
            let mut stream = accept_page(&listener).await;
            let body = compress(encoding, html.as_bytes());
            let headers = format!("HTTP/1.1 200 OK\r\nContent-Encoding: {coding}\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n");
            stream.write_all(headers.as_bytes()).await.unwrap();
            for chunk in body.chunks(7) {
                stream
                    .write_all(format!("{:x}\r\n", chunk.len()).as_bytes())
                    .await
                    .unwrap();
                stream.write_all(chunk).await.unwrap();
                stream.write_all(b"\r\n").await.unwrap();
            }
            stream.write_all(b"0\r\n\r\n").await.unwrap();
        }
    };
    let client = async {
        let plain = engine.fetch_markdown(&url, false).await.unwrap();
        let structured = engine.fetch(&url).await.unwrap();
        assert!(plain.markdown.contains("Résumé 東京"));
        assert_eq!(plain.markdown, structured.pruned.markdown);
    };
    tokio::join!(client, server);
}
