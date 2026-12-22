from anyeval.tracing.otlp_env import agent_otlp_env


def test_a_loopback_endpoint_is_rewritten_to_the_host_as_the_container_sees_it():
    env = {
        "OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:5055",
        "OTEL_EXPORTER_OTLP_HEADERS": "x-mlflow-experiment-id=1",
        "HOME": "/Users/me",
    }
    assert agent_otlp_env(env) == {
        "OTEL_EXPORTER_OTLP_ENDPOINT": "http://host.docker.internal:5055",
        "OTEL_EXPORTER_OTLP_HEADERS": "x-mlflow-experiment-id=1",
    }


def test_localhost_and_the_traces_endpoint_are_rewritten_too():
    env = {"OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": "http://localhost:5055/v1/traces"}
    assert agent_otlp_env(env, container_host="host.lima.internal") == {
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": "http://host.lima.internal:5055/v1/traces",
    }


def test_a_reachable_endpoint_is_passed_as_it_is():
    env = {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://mlflow.internal:5000", "OTEL_SERVICE_NAME": "anyeval"}
    assert agent_otlp_env(env) == {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://mlflow.internal:5000"}


def test_an_explicit_agent_endpoint_wins():
    env = {
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": "http://127.0.0.1:5055/v1/traces",
        "ANYEVAL_AGENT_OTLP_ENDPOINT": "http://192.168.5.2:5055",
    }
    assert agent_otlp_env(env) == {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://192.168.5.2:5055"}


def test_no_endpoint_means_no_exporter_settings():
    assert agent_otlp_env({"HOME": "/Users/me"}) == {}


def test_the_run_labels_reach_the_agent_unchanged():
    env = {
        "OTEL_EXPORTER_OTLP_ENDPOINT": "http://mlflow.internal:5000",
        "OTEL_RESOURCE_ATTRIBUTES": "arm=harness,note=a%2Cb",
    }
    assert agent_otlp_env(env)["OTEL_RESOURCE_ATTRIBUTES"] == "arm=harness,note=a%2Cb"


def test_labels_survive_an_explicit_agent_endpoint():
    env = {"ANYEVAL_AGENT_OTLP_ENDPOINT": "http://192.168.5.2:5055", "OTEL_RESOURCE_ATTRIBUTES": "arm=plain"}
    assert agent_otlp_env(env) == {
        "OTEL_EXPORTER_OTLP_ENDPOINT": "http://192.168.5.2:5055",
        "OTEL_RESOURCE_ATTRIBUTES": "arm=plain",
    }
