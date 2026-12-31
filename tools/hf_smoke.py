from modelswitch.providers import session
from modelswitch.schema import Profile, load

m = load("examples/support")[0]
repo = "HuggingFaceTB/SmolLM2-135M-Instruct"
p = Profile(
    id="hf-smoke",
    provider="transformers",
    model=repo,
    cards=[
        {
            "repo": repo,
            "revision": "12fd25f77366fa6b3b4b768ec3050bf629380bac",
            "license": "apache-2.0",
        }
    ],
)
with session(p, m) as ask:
    answer, inputs, outputs = ask("My invoice is missing.")
    assert answer and inputs and outputs
    print("Transformers CPU inference passed")
