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
