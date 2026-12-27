//! Offline snapshot of IANA's special-purpose registries, checked 2026-12-26.
//! https://www.iana.org/assignments/iana-ipv4-special-registry/
//! https://www.iana.org/assignments/iana-ipv6-special-registry/
//!
//! IANA supplies the prefixes. Expected decisions follow AeroBrowse's default
//! policy, which also excludes whole protocol blocks and transition mechanisms
//! even where IANA marks individual assignments globally reachable.

use super::*;
use ipnet::IpNet;

fn assert_destination(ip: IpAddr, public: bool) {
    let expected = if public {
        Ok(())
    } else {
        Err("BLOCKED_DESTINATION".to_owned())
    };
    assert_eq!(public_ip(ip), public, "classification of {ip}");
    assert_eq!(check_ip(ip, &[]), expected, "resolved address {ip}");
    let url = format!("https://{}/", SocketAddr::new(ip, 443));
    assert_eq!(parse_url(&url).map(|_| ()), expected, "literal {url}");
}

fn assert_prefixes(prefixes: &[&str], public: bool) {
    for prefix in prefixes {
        let net: IpNet = prefix.parse().unwrap();
        assert_destination(net.network(), public);
        if net.broadcast() != net.network() {
            assert_destination(net.broadcast(), public);
        }
    }
}

#[test]
fn ipv4_special_purpose_prefixes() {
    assert_prefixes(
        &[
            "0.0.0.0/8",
            "0.0.0.0/32",
            "10.0.0.0/8",
            "100.64.0.0/10", // Shared address space (CGNAT)
            "127.0.0.0/8",
            "169.254.0.0/16",
            "172.16.0.0/12",
            "192.0.0.0/24",
            "192.0.0.0/29",
            "192.0.0.8/32",
            "192.0.0.9/32",
            "192.0.0.10/32",
            "192.0.0.170/32",
            "192.0.0.171/32",
            "192.0.2.0/24",
            "192.88.99.0/24",
            "192.88.99.2/32",
            "192.168.0.0/16",
            "198.18.0.0/15", // Benchmarking
            "198.51.100.0/24",
            "203.0.113.0/24",
            "240.0.0.0/4",
            "255.255.255.255/32",
        ],
        false,
    );
    assert_prefixes(
        &["192.31.196.0/24", "192.52.193.0/24", "192.175.48.0/24"],
        true,
    );
}

#[test]
fn ipv4_special_use_blocks_do_not_cover_the_whole_192_0_prefix() {
    assert_prefixes(
        &[
            "192.0.1.0/24",
            "192.0.3.0/24",
            "192.0.66.0/24",
            "192.0.78.0/24",
            "192.0.255.0/24",
        ],
        true,
    );
    let public = "192.0.66.42:443".parse().unwrap();
    let answers = vec![public, "[2606:4700::1111]:443".parse().unwrap()];
    assert_eq!(validate_resolution(answers.clone(), &[]).unwrap(), answers);

    // Neither protocol assignments nor TEST-NET-1 can be opted into.
    let broad = ["0.0.0.0/0".parse().unwrap()];
    for blocked in ["192.0.0.9:443", "192.0.2.1:443"] {
        let mixed = vec![public, blocked.parse().unwrap()];
        for allowed in [&[][..], &broad[..]] {
            assert_eq!(
                validate_resolution(mixed.clone(), allowed).unwrap_err(),
                "BLOCKED_DESTINATION"
            );
        }
    }
}

#[test]
fn ipv6_special_purpose_prefixes() {
    assert_prefixes(
        &[
            "::1/128",
            "::/128",
            "::ffff:0:0/96", // IPv4-mapped
            "64:ff9b::/96",  // NAT64
            "64:ff9b:1::/48",
            "100::/64",
            "100:0:0:1::/64",
            "2001::/23",
            "2001::/32", // Teredo
            "2001:1::1/128",
            "2001:1::2/128",
            "2001:1::3/128",
            "2001:2::/48", // Benchmarking
            "2001:3::/32",
            "2001:4:112::/48",
            "2001:10::/28",
            "2001:20::/28",
            "2001:30::/28",
            "2001:db8::/32",
            "2002::/16", // 6to4
            "3fff::/20",
            "5f00::/16",
            "fc00::/7",
            "fe80::/10",
        ],
        false,
    );
    assert_prefixes(&["2620:4f:8000::/48"], true);
}

#[test]
fn multicast_is_outside_the_unicast_registries() {
    assert_prefixes(&["224.0.0.0/4", "ff00::/8"], false);
}

#[tokio::test]
async fn literal_resolution_applies_policy_and_selects_the_destination_port() {
    for (url, socket) in [
        ("https://[2606:4700::1111]/", "[2606:4700::1111]:443"),
        ("http://93.184.216.34:8080/", "93.184.216.34:8080"),
    ] {
        let target = Url::parse(url).unwrap();
        assert_eq!(
            resolve_with_allowlist(&target, &[]).await.unwrap(),
            [socket.parse::<SocketAddr>().unwrap()]
        );
    }
    let local = Url::parse("http://127.0.0.1/").unwrap();
    assert_eq!(
        resolve_with_allowlist(&local, &[]).await.unwrap_err(),
        "BLOCKED_DESTINATION"
    );
}

#[test]
fn empty_dns_answer_is_a_resolution_error() {
    assert_eq!(validate_resolution(vec![], &[]).unwrap_err(), "DNS_ERROR");
}

#[test]
fn public_dns_answers_retain_both_families_and_the_requested_port() {
    let answers = vec![
        "93.184.216.34:8443".parse().unwrap(),
        "[2606:4700::1111]:8443".parse().unwrap(),
    ];
    assert_eq!(validate_resolution(answers.clone(), &[]).unwrap(), answers);
}

#[test]
fn one_blocked_dns_answer_rejects_the_whole_set_in_any_position() {
    let public = [
        "93.184.216.34:443".parse().unwrap(),
        "[2606:4700::1111]:443".parse().unwrap(),
    ];
    for blocked in ["10.0.0.1:443", "[fd00::1]:443", "[::ffff:127.0.0.1]:443"] {
        for position in 0..=public.len() {
            let mut answers = public.to_vec();
            answers.insert(position, blocked.parse().unwrap());
            assert_eq!(
                validate_resolution(answers, &[]).unwrap_err(),
                "BLOCKED_DESTINATION",
                "{blocked} at index {position}"
            );
        }
    }
}

#[test]
fn a_development_exception_applies_only_to_matching_dns_answers() {
    let allowed = ["127.0.0.1/32".parse().unwrap()];
    let mut answers = vec![
        "93.184.216.34:80".parse().unwrap(),
        "127.0.0.1:80".parse().unwrap(),
    ];
    assert_eq!(
        validate_resolution(answers.clone(), &allowed).unwrap(),
        answers
    );
    answers.push("127.0.0.2:80".parse().unwrap());
    assert_eq!(
        validate_resolution(answers, &allowed).unwrap_err(),
        "BLOCKED_DESTINATION"
    );
}
