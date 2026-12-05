use super::*;

const RESULT_LIMIT: usize = 1_000_000;

pub(super) fn compact_snapshot(mut value: Value) -> Value {
    if value["success"].as_bool() != Some(true) || !value["markdown"].is_string() {
        return value;
    }
    if let Some(object) = value.as_object_mut() {
        object.retain(|key, _| {
            !["original_tokens", "extracted_tokens", "tokenizer"].contains(&key.as_str())
        });
        object.retain(|key, _| {
            ![
                "original_chars",
                "pruned_chars",
                "character_reduction_pct",
                "token_reduction_pct",
            ]
            .contains(&key.as_str())
        });
    }
    if let Some(actions) = value["actions"].as_array_mut() {
        for action in actions {
            if let Some(object) = action.as_object_mut() {
                object.retain(|key, _| {
                    ![
                        "element_type",
                        "accessible_name",
                        "visible",
                        "value",
                        "generation",
                    ]
                    .contains(&key.as_str())
                });
            }
        }
    }
    value["output_format"] = json!("compact");
    value["omitted_fields"] = json!(["original_tokens", "extracted_tokens", "tokenizer"]);
    value
}

impl FidelitySession {
    async fn current_url(&mut self) -> Result<String, String> {
        let tree = self.call("Page.getFrameTree", json!({}), true).await?;
        let url = tree["frameTree"]["frame"]["url"]
            .as_str()
            .ok_or("NO_ACTIVE_PAGE")?;
        self.policy.parse(url).map_err(|_| "NO_ACTIVE_PAGE")?;
        Ok(url.into())
    }

    pub(super) async fn pdf(&mut self, request: &Value) -> Result<Value, String> {
        self.current_url().await?;
        let landscape = match request.get("landscape") {
            None => false,
            Some(value) => value.as_bool().ok_or("INVALID_ARGUMENT")?,
        };
        let result = self
            .call(
                "Page.printToPDF",
                json!({"landscape":landscape,"printBackground":true,"paperWidth":8.27,"paperHeight":11.7}),
                true,
            )
            .await?;
        let data = result["data"].as_str().ok_or("PDF_FAILED")?;
        if data.len() > MAX_BYTES * 2 {
            return Err("RESPONSE_TOO_LARGE".into());
        }
        let bytes = STANDARD.decode(data).map_err(|_| "PDF_FAILED")?;
        if bytes.len() > MAX_BYTES {
            return Err("RESPONSE_TOO_LARGE".into());
        }
        if !bytes.starts_with(b"%PDF-") {
            return Err("PDF_FAILED".into());
        }
        Ok(json!({"success":true,"mime_type":"application/pdf","data":data}))
    }

    pub(super) async fn page_evaluate(&mut self, request: &Value) -> Result<Value, String> {
        let expression = request["expression"].as_str().ok_or("INVALID_ARGUMENT")?;
        if expression.is_empty() || expression.len() > 65536 {
            return Err("INVALID_ARGUMENT".into());
        }
        let timeout = match request.get("timeout_ms") {
            None => 1000,
            Some(value) => value.as_u64().ok_or("INVALID_ARGUMENT")?,
        };
        if !(1..=5000).contains(&timeout) {
            return Err("INVALID_ARGUMENT".into());
        }
        self.current_url().await?;
        self.generation.clear();
        let wrapped = format!(
            "(()=>{{const value=({expression});if(value===undefined||(value&&typeof value.then==='function'))return {{error:'UNSUPPORTED_RESULT'}};const data=JSON.stringify(value);if(data===undefined)return {{error:'UNSUPPORTED_RESULT'}};return data.length>{RESULT_LIMIT}?{{error:'RESPONSE_TOO_LARGE'}}:{{data}};}})()"
        );
        let response = self
            .call(
                "Runtime.evaluate",
                json!({"expression":wrapped,"returnByValue":true,"timeout":timeout}),
                true,
            )
            .await
            .map_err(|code| {
                if code == "CDP_OPERATION_FAILED" {
                    "EVALUATION_FAILED".into()
                } else {
                    code
                }
            })?;
        if response.get("exceptionDetails").is_some() {
            return Err("EVALUATION_FAILED".into());
        }
        let value = decode_result(&response["result"]["value"])?;
        Ok(json!({"success":true,"value":value}))
    }

    pub(super) async fn storage(&mut self, request: &Value) -> Result<Value, String> {
        let area = optional_string(request, "area", "local")?;
        let action = optional_string(request, "action", "get")?;
        if !["local", "session"].contains(&area)
            || !["get", "set", "remove", "clear"].contains(&action)
        {
            return Err("INVALID_ARGUMENT".into());
        }
        for name in ["key", "value"] {
            if request
                .get(name)
                .is_some_and(|v| !v.is_null() && !v.is_string())
            {
                return Err("INVALID_ARGUMENT".into());
            }
        }
        if (["set", "remove"].contains(&action) && !request["key"].is_string())
            || (action == "set" && !request["value"].is_string())
        {
            return Err("INVALID_ARGUMENT".into());
        }
        let args = json!({"action":action,"key":request["key"],"value":request["value"]});
        if args.to_string().len() > RESULT_LIMIT {
            return Err("REQUEST_TOO_LARGE".into());
        }
        let url = self.current_url().await?;
        let tree = self.call("Page.getFrameTree", json!({}), true).await?;
        let world = self.call("Page.createIsolatedWorld", json!({"frameId":tree["frameTree"]["frame"]["id"],"worldName":"AeroBrowse storage"}), true).await?;
        let expression = format!(
            "(()=>{{const s=window.{area}Storage,a={args};if(a.action==='set')s.setItem(a.key,a.value);if(a.action==='remove')s.removeItem(a.key);if(a.action==='clear')s.clear();let value=null;if(a.action==='get')value=a.key===null?Object.fromEntries(Object.entries(s)):s.getItem(a.key);const data=JSON.stringify(value);return data.length>{RESULT_LIMIT}?{{error:'RESPONSE_TOO_LARGE'}}:{{data}};}})()"
        );
        if action != "get" {
            self.generation.clear();
        }
        let response = self.call("Runtime.evaluate", json!({"expression":expression,"contextId":world["executionContextId"],"returnByValue":true,"timeout":1000}), true).await?;
        if response.get("exceptionDetails").is_some() {
            return Err("STORAGE_FAILED".into());
        }
        let value = decode_result(&response["result"]["value"])?;
        let origin = url::Url::parse(&url)
            .map_err(|_| "NO_ACTIVE_PAGE")?
            .origin()
            .ascii_serialization();
        Ok(json!({"success":true,"origin":origin,"area":area,"value":value}))
    }

    pub(super) async fn cookies(&mut self, request: &Value) -> Result<Value, String> {
        let action = optional_string(request, "action", "get")?;
        if !["get", "set", "clear"].contains(&action) {
            return Err("INVALID_ARGUMENT".into());
        }
        let name = request.get("name").filter(|v| !v.is_null());
        if let Some(name) = name {
            let name = name.as_str().ok_or("INVALID_ARGUMENT")?;
            if name.is_empty()
                || !name
                    .bytes()
                    .all(|c| c.is_ascii_alphanumeric() || b"!#$%&'*+.^_`|~-".contains(&c))
            {
                return Err("INVALID_ARGUMENT".into());
            }
        }
        if action == "set" {
            let value = request["value"].as_str().ok_or("INVALID_ARGUMENT")?;
            if name.is_none()
                || !value
                    .bytes()
                    .all(|c| (0x21..=0x7e).contains(&c) && !b";,\"\\".contains(&c))
            {
                return Err("INVALID_ARGUMENT".into());
            }
        }
        if json!([name, request["value"]]).to_string().len() > 4096 {
            return Err("REQUEST_TOO_LARGE".into());
        }
        let url = self.current_url().await?;
        if action != "get" {
            self.generation.clear();
        }
        if action == "set" {
            let set = self
                .call(
                    "Network.setCookie",
                    json!({"name":name,"value":request["value"],"url":url}),
                    true,
                )
                .await?;
            if set["success"].as_bool() != Some(true) {
                return Err("COOKIE_FAILED".into());
            }
        }
        let result = self
            .call("Network.getCookies", json!({"urls":[url]}), true)
            .await?;
        let mut cookies = result["cookies"]
            .as_array()
            .ok_or("COOKIE_FAILED")?
            .iter()
            .filter(|cookie| name.is_none_or(|name| cookie["name"] == *name))
            .cloned()
            .collect::<Vec<_>>();
        if action == "clear" {
            for cookie in &cookies {
                self.call(
                    "Network.deleteCookies",
                    json!({"name":cookie["name"],"domain":cookie["domain"],"path":cookie["path"]}),
                    true,
                )
                .await?;
            }
            cookies.clear();
        }
        if serde_json::to_vec(&cookies)
            .map_err(|_| "COOKIE_FAILED")?
            .len()
            > RESULT_LIMIT
        {
            return Err("RESPONSE_TOO_LARGE".into());
        }
        Ok(json!({"success":true,"cookies":cookies}))
    }
}

fn optional_string<'a>(request: &'a Value, key: &str, default: &'a str) -> Result<&'a str, String> {
    request.get(key).map_or(Ok(default), |v| {
        v.as_str().ok_or_else(|| "INVALID_ARGUMENT".into())
    })
}

fn decode_result(result: &Value) -> Result<Value, String> {
    if let Some(error) = result["error"].as_str() {
        return Err(error.into());
    }
    let data = result["data"].as_str().ok_or("UNSUPPORTED_RESULT")?;
    if data.len() > RESULT_LIMIT {
        return Err("RESPONSE_TOO_LARGE".into());
    }
    serde_json::from_str(data).map_err(|_| "UNSUPPORTED_RESULT".into())
}
