"""In-memory adapter for the bundled synthetic Core cohort only."""
import json
import os

from app.libs.ai import embedding
from app.services.analysis.assessment import Selections
from app.workflows.case_analysis import analyze_case
from evals import release_openai as release
from evals.run_quality import DATASET, _attachment


class ReviewClient(release.ReleaseClient):
    def __init__(self, key, budget, audit):
        super().__init__(key, budget, audit)
        self.requests = []

    def generate(self, schema, **kwargs):
        if schema is not Selections:
            raise ValueError("Unexpected assessment schema")
        self.mask_args = (tuple(kwargs["identifiers"]), kwargs["reference_date"])
        self.titles = kwargs["recognized_titles"]
        masked = self.mask(kwargs["payload"])
        self.requests.extend(masked["criteria"])
        if self.key is None:
            return Selections(findings=[])
        return super().generate(schema, **kwargs)

    def mask(self, data):
        return self._prepare_payload(data, *self.mask_args, recognized_titles=self.titles)


def answer_text(item, model):
    citation = item.get("citation") or {}
    return model.mask(f"{item['result']}. {citation.get('excerpt') or ''}".strip())


def review_rows(label, result, model):
    policy = result.get("policy") or {}
    if (policy.get("id"), str(policy.get("version"))) != (
        label["policy_id"], str(label["policy_version"])
    ):
        raise ValueError("Review selected a different policy or version")
    actual = {item["criterion_id"]: item for item in result["criteria"]}
    for gold in label["expected_criteria"]:
        cid = gold["criterion_id"]
        paths = [p for p in model.requests if p["criterion_id"] == cid
                 or p["criterion_id"].startswith(cid + "-")]
        if not paths or not paths[0]["evidence"] or cid not in actual:
            raise ValueError(f"Incomplete assessment for {cid}")
        # Alternative rules share the same ranked passages. Reassemble sentence IDs.
        passages = {}
        for key, sentence in paths[0]["evidence"].items():
            passages.setdefault(key.rsplit("S", 1)[0], []).append(sentence)
        rule = " OR ".join(p["rule"] for p in paths)
        docs = ", ".join(paths[0]["required_documents"])
        yield dict(name=f"{label['case_id']}/{cid}",
                   input=f"Is the criterion met? Cite evidence. {rule} Required documents: {docs}",
                   retrieval_context=[" ".join(group) for group in passages.values()],
                   expected_output=answer_text(gold, model),
                   actual_output=answer_text(actual[cid], model))


def run_review(limit, judge, live, score, *, progress=None):
    key = None
    if live:
        release.verify(DATASET)
        key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not key:
            raise SystemExit("Missing OpenAI credential")
    if not live:
        # Keep the offline CLI on in-process similarity even in a configured worker shell.
        os.environ.pop("POLICYLENS_DATABASE_URL", None)
        os.environ.pop("DATABASE_URL", None)
    os.environ.setdefault("POLICYLENS_MODEL_DIR", str(DATASET.parents[1] / ".artifacts/retrieval-models"))
    os.environ.update(POLICYLENS_DATASET_ROOT=str(DATASET.parent),
                      POLICYLENS_GENERATION_PROVIDER="openai",
                      POLICYLENS_OPENAI_BASE_URL=release.BASE, POLICYLENS_OPENAI_MODEL=release.CHAT,
                      POLICYLENS_EMBED_MODEL="medcpt", POLICYLENS_EMBED_BACKEND="medcpt",
                      POLICYLENS_RERANKER="medcpt")
    profile = embedding.profile_name()
    cross = embedding._validate_revision((embedding.root() / "medcpt-cross/revision").read_text().strip())
    labels = json.loads((DATASET / "evaluation/labelled_cases.json").read_text())[:limit]
    budget = release.Budget()
    rows = []
    criteria = 0
    for label in labels:
        stages = set()

        def audit(event):
            if event["status"] == "complete":
                stages.add(event["stage"])

        model = ReviewClient(key, budget, audit)
        case = dict(id=label["case_id"], service_code=label["service_code"], plan_id=label["plan_id"])
        path = _attachment(DATASET, label)
        document = dict(id=label["attachment"], filename=path.name, data=path.read_bytes(), version=1)
        result = analyze_case(case=case, documents=[document], search_mode="bm25", model=model, audit=audit)
        required = {"embedding", "reranking"}
        if live:
            required.add("generation")
        if not required <= stages or not model.requests:
            raise RuntimeError("Required review stages did not complete")
        batch = list(review_rows(label, result, model))
        criteria += len(batch)
        if progress is not None:
            if not live or not batch:
                raise ValueError("Expected scored criteria")
            results = score(batch, judge)["results"]
            if len(results) != len(batch):
                raise ValueError("Incomplete DeepEval batch")
            progress([result["scores"] for result in results])
        else:
            rows.extend(batch)
    report = dict(retriever=profile, cross_encoder=cross, live=live, cases=len(labels),
                  criteria=criteria, generator=release.CHAT if live else "offline-empty-selections",
                  judge=judge if live else None)
    if live and progress is None:
        report.update(score(rows, judge))
    return report
