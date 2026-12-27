use super::*;

const LIMIT: usize = 2 * 1024 * 1024;
const RUNTIME: &str = include_str!("../../aerobrowse/portable_runtime.js");

impl FidelitySession {
    async fn portable_eval(&mut self, args: Value) -> Result<Value, String> {
        self.refresh_action_world().await?;
        let result = self
            .call(
                "Runtime.evaluate",
                json!({
                    "expression":format!("({RUNTIME})({args})"),
                    "contextId":self.context,"returnByValue":true,"awaitPromise":true
                }),
                true,
            )
            .await?;
        if result.get("exceptionDetails").is_some() {
            return Err("PORTABLE_DATA_FAILED".into());
        }
        let value = result["result"]["value"].clone();
        if let Some(code) = value["error"].as_str() {
            return Err(code.into());
        }
        if value.is_null() {
            return Err("PORTABLE_DATA_FAILED".into());
        }
        Ok(value)
    }

    pub(super) async fn portable_data(&mut self, request: &Value) -> Result<Value, String> {
        if request["operation"] == "transfer" {
            if request["action"] == "upload_begin" {
                let name = request["name"].as_str().ok_or("INVALID_ARGUMENT")?;
                let mime = request["mime_type"]
                    .as_str()
                    .unwrap_or("application/octet-stream");
                if name.is_empty()
                    || name.len() > 128
                    || !name.as_bytes()[0].is_ascii_alphanumeric()
                    || !name
                        .bytes()
                        .all(|c| c.is_ascii_alphanumeric() || b"._ -".contains(&c))
                    || !mime.split_once('/').is_some_and(|(a, b)| {
                        !a.is_empty()
                            && !b.is_empty()
                            && a.bytes()
                                .chain(b.bytes())
                                .all(|c| c.is_ascii_alphanumeric() || b".+-".contains(&c))
                    })
                {
                    return Err("INVALID_ARGUMENT".into());
                }
            }
            if request["action"] == "download_begin" || request["action"] == "download_stream_begin"
            {
                self.policy
                    .parse(request["url"].as_str().ok_or("INVALID_ARGUMENT")?)?;
            }
            let result = self.portable_eval(request.clone()).await?;
            if request["action"] == "upload_finish" {
                return self.live_snapshot().await;
            }
            return Ok(result);
        }
        if request["operation"] == "download" {
            self.policy
                .parse(request["url"].as_str().ok_or("INVALID_ARGUMENT")?)?;
            return self.portable_eval(request.clone()).await;
        }
        let action = match request.get("action") {
            None => "export",
            Some(value) => value.as_str().ok_or("INVALID_ARGUMENT")?,
        };
        if !["import", "export"].contains(&action)
            || (action == "export" && !request["state"].is_null())
        {
            return Err("INVALID_ARGUMENT".into());
        }
        if action == "import" && request["state"].to_string().len() > LIMIT {
            return Err("REQUEST_TOO_LARGE".into());
        }
        let mut args = request.clone();
        args["action"] = json!(action);
        let mut result = self.portable_eval(args).await?;
        if action == "import" {
            let cookies = request["state"]["cookies"]
                .as_array()
                .ok_or("INVALID_ARGUMENT")?;
            let origin = result["origin"]
                .as_str()
                .ok_or("INVALID_ARGUMENT")?
                .to_owned();
            let token = result["token"].clone();
            let host = url::Url::parse(&origin)
                .map_err(|_| "INVALID_ARGUMENT")?
                .host_str()
                .ok_or("INVALID_ARGUMENT")?
                .to_owned();
            let previous = self.call("Network.getAllCookies", json!({}), true).await?;
            let previous = previous["cookies"].as_array().ok_or("COOKIE_FAILED")?;
            let mut touched = Vec::new();
            let imported: Result<(), String> = async {
                self.portable_eval(json!({"action":"apply","token":token}))
                    .await?;
                for cookie in cookies {
                    self.portable_eval(json!({"action":"check","token":token}))
                        .await?;
                    touched.push(cookie.clone());
                    let mut cookie = cookie.clone();
                    cookie["url"] = json!(format!("{origin}/"));
                    let restored = self.call("Network.setCookie", cookie, true).await?;
                    if restored["success"] != true {
                        return Err("COOKIE_FAILED".into());
                    }
                }
                self.portable_eval(json!({"action":"commit","token":token}))
                    .await?;
                Ok(())
            }
            .await;
            if let Err(error) = imported {
                let rolled_back: Result<(), String> = async {
                    for cookie in touched.iter().rev() {
                        self.call("Network.deleteCookies", json!({
                            "name":cookie["name"],"domain":host,"path":cookie["path"]
                        }), true).await?;
                        if let Some(saved) = previous.iter().find(|saved| {
                            saved["name"] == cookie["name"] && saved["path"] == cookie["path"]
                                && saved["domain"] == host && saved.get("partitionKey").is_none()
                        }) {
                            let mut restored = json!({"name":saved["name"],"value":saved["value"],
                                "path":saved["path"],"secure":saved["secure"],"httpOnly":saved["httpOnly"],
                                "url":format!("{origin}/")});
                            for key in ["sameSite", "priority", "sameParty", "sourceScheme", "sourcePort"] {
                                if let Some(value) = saved.get(key) {
                                    restored[key] = value.clone();
                                }
                            }
                            if saved["expires"].as_f64().is_some_and(|expiry| expiry > 0.0) {
                                restored["expires"] = saved["expires"].clone();
                            }
                            let mut source = url::Url::parse(&origin).map_err(|_| "STATE_ROLLBACK_FAILED")?;
                            source.set_scheme(if saved["sourceScheme"] == "Secure" { "https" } else { "http" }).map_err(|_| "STATE_ROLLBACK_FAILED")?;
                            if let Some(port) = saved["sourcePort"].as_u64().and_then(|port| u16::try_from(port).ok()) {
                                source.set_port(Some(port)).map_err(|_| "STATE_ROLLBACK_FAILED")?;
                            }
                            restored["url"] = json!(source.as_str());
                            let restored = self.call("Network.setCookie", restored, true).await?;
                            if restored["success"] != true {
                                return Err("STATE_ROLLBACK_FAILED".into());
                            }
                        }
                    }
                    self.portable_eval(json!({"action":"rollback","token":token})).await?;
                    Ok(())
                }.await;
                if rolled_back.is_err() {
                    self.poisoned = true;
                    let _ = self.child.kill().await;
                    return Err("STATE_ROLLBACK_FAILED".into());
                }
                return Err(error);
            }
            self.generation.clear();
            return Ok(json!({"success":true,"origin":origin}));
        }
        let url = self
            .call(
                "Runtime.evaluate",
                json!({"expression":"location.href","returnByValue":true}),
                true,
            )
            .await?;
        let current = self
            .call(
                "Network.getCookies",
                json!({"urls":[url["result"]["value"]]}),
                true,
            )
            .await?;
        let cookies = current["cookies"].as_array().ok_or("COOKIE_FAILED")?.iter()
            .filter(|cookie| cookie["domain"].as_str().is_some_and(|domain| !domain.starts_with('.')) && cookie.get("partitionKey").is_none())
            .map(|cookie| json!({"name":cookie["name"],"value":cookie["value"],"path":cookie["path"],"secure":cookie["secure"],"httpOnly":cookie["httpOnly"],"sameSite":cookie.get("sameSite").unwrap_or(&json!("Lax"))}))
            .collect::<Vec<_>>();
        if cookies.len() > 100 {
            return Err("RESPONSE_TOO_LARGE".into());
        }
        result["value"]["cookies"] = json!(cookies);
        if result["value"].to_string().len() > LIMIT {
            return Err("RESPONSE_TOO_LARGE".into());
        }
        Ok(json!({"success":true,"state":result["value"]}))
    }

    pub(super) async fn upload(&mut self, request: &Value) -> Result<Value, String> {
        let name = request["name"].as_str().ok_or("INVALID_ARGUMENT")?;
        let data = request["data"].as_str().ok_or("INVALID_ARGUMENT")?;
        let mime = request
            .get("mime_type")
            .and_then(Value::as_str)
            .unwrap_or("application/octet-stream");
        let valid_token = |part: &str| {
            !part.is_empty()
                && part
                    .bytes()
                    .all(|c| c.is_ascii_alphanumeric() || b".+-".contains(&c))
        };
        if name.is_empty()
            || name.len() > 128
            || !name.as_bytes()[0].is_ascii_alphanumeric()
            || !name
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || b"._ -".contains(&c))
            || !mime
                .split_once('/')
                .is_some_and(|(a, b)| valid_token(a) && valid_token(b))
        {
            return Err("INVALID_ARGUMENT".into());
        }
        if data.len() > 4 * LIMIT.div_ceil(3) {
            return Err("REQUEST_TOO_LARGE".into());
        }
        let bytes = STANDARD.decode(data).map_err(|_| "INVALID_ARGUMENT")?;
        if bytes.len() > LIMIT {
            return Err("REQUEST_TOO_LARGE".into());
        }
        let id = request["action_id"].as_str().ok_or("INVALID_ACTION_ID")?;
        let generation = request
            .get("generation")
            .filter(|v| !v.is_null())
            .and_then(Value::as_str)
            .unwrap_or(&self.generation);
        if self.generation.is_empty()
            || generation != self.generation
            || !id.starts_with(&(self.generation.clone() + ":"))
        {
            return Err("STALE_ACTION_ID".into());
        }
        let args = json!({"id":id,"generation":generation,"operation":"upload","value":{"name":name,"data":data,"mime_type":mime}});
        let result = self
            .evaluate(format!("globalThis.__aeroState.perform({args})"))
            .await?;
        if result["success"] != true {
            return Err(result["error"]["code"]
                .as_str()
                .unwrap_or("UPLOAD_FAILED")
                .into());
        }
        self.live_snapshot().await
    }
}
