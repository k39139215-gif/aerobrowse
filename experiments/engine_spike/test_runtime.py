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
