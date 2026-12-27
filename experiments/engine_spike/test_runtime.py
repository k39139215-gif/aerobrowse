import json

from experiments.engine_spike.runtime import Runtime


def test_script_dom_mutation_timer_and_event():
    with Runtime(
        '<html><body><div id="app"></div></body></html>', "http://127.0.0.1:7777/"
    ) as runtime:
        runtime.execute(
            "document.querySelector('#app').innerHTML='<button id=\"b\">Before</button>';document.querySelector('#b').addEventListener('click',()=>setTimeout(()=>document.querySelector('#b').textContent='After',5));document.querySelector('#b').dispatchEvent(new Event('click'));"
        )
        runtime.drain()
        assert "After" in runtime.serialize()
        assert "Before" not in runtime.serialize()


def test_engine_host_bindings_are_absent_and_unknown_api_is_logged():
    with Runtime("<html><body></body></html>", "http://127.0.0.1:7777/") as runtime:
        assert (
            json.loads(
                runtime.execute(
                    "JSON.stringify([typeof require,typeof process,typeof std,typeof os])"
                )
            )
            == ["undefined"] * 4
        )
        runtime.execute("document.someUnimplementedFeature")
        assert any(
            item["api"] == "document.someUnimplementedFeature"
            for item in runtime.diagnostics()
        )


def test_framework_bootstrap_browser_globals_and_form_properties():
    with Runtime(
        "<html><body><input id='name'><select id='choice'><option value='a'>A</option></select><svg id='icon'></svg></body></html>",
        "http://127.0.0.1:7777/",
    ) as runtime:
        observed = json.loads(
            runtime.execute(
                "JSON.stringify({performance:typeof performance?.now==='function',"
                "iframe:typeof HTMLIFrameElement==='function',"
                "svg:typeof SVGElement==='function',"
                "active:document.activeElement===document.body,"
                "inputType:document.querySelector('#name').type,"
                "optionCount:document.querySelector('#choice').options.length,"
                "svgInstance:document.querySelector('#icon') instanceof SVGElement})"
            )
        )
        assert observed == {
            "performance": True,
            "iframe": True,
            "svg": True,
            "active": True,
            "inputType": "text",
            "optionCount": 1,
            "svgInstance": True,
        }


def test_custom_element_root_lookup_reaches_the_owner_document():
    with Runtime(
        "<html><body><app-root></app-root></body></html>",
        "http://127.0.0.1:7777/",
    ) as runtime:
        observed = json.loads(
            runtime.execute(
                "JSON.stringify({rootIsDocument:document.querySelector('app-root').getRootNode()===document,"
                "mainCanBeCreated:document.createElement('main').localName==='main'})"
            )
        )
        assert observed == {"rootIsDocument": True, "mainCanBeCreated": True}


def test_console_error_diagnostics_retain_error_stack():
    with Runtime("<html><body></body></html>", "http://127.0.0.1:7777/") as runtime:
        runtime.execute("console.error('framework boundary', new Error('root lookup'))")

        diagnostic = runtime.diagnostics()[0]
        assert diagnostic["kind"] == "console_error"
        assert "root lookup" in diagnostic["message"]
        assert "owned-script" in diagnostic["stack"]


def test_parser_inserts_implicit_head_before_body():
    with Runtime(
        "<!doctype html><html><body><app-root></app-root></body></html>",
        "http://127.0.0.1:7777/",
    ) as runtime:
        observed = json.loads(
            runtime.execute(
                "JSON.stringify({head:document.head?.localName,bodyParent:document.body.parentNode?.localName})"
            )
        )
        assert observed == {"head": "head", "bodyParent": "html"}


def test_query_selector_list_unions_matches_in_document_order():
    with Runtime(
        "<html><head><style data-app='x'></style><link data-app='y'></head><body><div></div></body></html>",
        "http://127.0.0.1:7777/",
    ) as runtime:
        observed = json.loads(
            runtime.execute(
                'JSON.stringify(document.head.querySelectorAll(\'style[data-app="x"],link[data-app="y"]\').map(node=>node.localName))'
            )
        )
        assert observed == ["style", "link"]


def test_open_shadow_root_keeps_nodes_in_separate_tree():
    with Runtime(
        "<html><body><div id='host'><span>light child</span></div></body></html>",
        "http://127.0.0.1:7777/",
    ) as runtime:
        observed = json.loads(
            runtime.execute(
                "const host=document.querySelector('#host');"
                "const root=host.attachShadow({mode:'open'});"
                "root.innerHTML='<p>shadow child</p><span hidden>secret</span>';"
                "JSON.stringify({open:host.shadowRoot===root,mode:root.mode,"
                "hostText:host.textContent,rootText:root.textContent,"
                "rootHost:root.host===host,rootNode:root.getRootNode()===root})"
            )
        )
        assert observed == {
            "open": True,
            "mode": "open",
            "hostText": "light child",
            "rootText": "shadow childsecret",
            "rootHost": True,
            "rootNode": True,
        }


def test_same_origin_frame_exposes_its_document():
    with Runtime(
        "<html><body><iframe id='frame' src='/frame'></iframe></body></html>",
        "http://127.0.0.1:7777/",
        frame_documents={
            "3": {
                "accessible": True,
                "url": "http://127.0.0.1:7777/frame",
                "html": "<p>frame value</p>",
            }
        },
    ) as runtime:
        observed = json.loads(
            runtime.execute(
                "const frame=document.querySelector('#frame');"
                "JSON.stringify({ready:frame.contentDocument?.readyState,"
                "text:frame.contentDocument?.querySelector('p')?.textContent,"
                "url:frame.contentDocument?.URL})"
            )
        )
        assert observed == {
            "ready": "complete",
            "text": "frame value",
            "url": "http://127.0.0.1:7777/frame",
        }


def test_cross_origin_frame_has_no_content_document():
    with Runtime(
        "<html><body><iframe id='frame' src='http://other.test/secret'></iframe></body></html>",
        "http://127.0.0.1:7777/",
        frame_documents={
            "3": {"accessible": False, "url": "http://other.test/secret", "html": None}
        },
    ) as runtime:
        assert (
            runtime.execute("document.querySelector('#frame').contentDocument===null")
            == "true"
        )
