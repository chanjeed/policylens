# Case Copilot stream | 17 December 2026

The [assignment questions](../../backend/tests/agents/test_copilot_workflow.py) ran against the working tree based on 2a35246 in an isolated directory in the demo API container. Each run used FastAPI TestClient, authenticated demo roles, fresh in-memory SQLite, preanalysed synthetic cases, the Agents SDK and live gpt-6-luna routing. The model received masked questions and tool descriptions. Local tools read the records. Timing covers POST through the completed SSE response, excluding login and fixture setup.

The MRI checks cover unclear, unmet and met criteria, a motor deficit exception, policy pages, a clinical citation, missing documentation and absence of a final decision. Nurse and physician risk checks cover the ordered overdue and next-24-hour list, blockers and next actions. They exclude completed, standard and out-of-window requests. Four unauthorized roles were rejected on the non-streaming endpoint.

## Observations

The initial checklist implementation passed 25/25 answers. Three times exceeded eight seconds (56.679, 11.384 and 9.187 s). Their cause was not isolated. With low reasoning effort and audit checks for a single selected tool, 25/25 answers passed. Median was 0.528 s and nearest-rank P95 was 1.027 s. Each column reports seconds.

| Run | MRI unclear | MRI unmet | MRI met | Risk nurse | Risk physician |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 1.027 | 0.528 | 0.549 | 0.516 | 0.487 |
| 2 | 0.941 | 0.822 | 0.496 | 0.758 | 0.486 |
| 3 | 0.866 | 0.524 | 0.570 | 0.526 | 0.650 |
| 4 | 1.250 | 0.440 | 0.493 | 0.467 | 0.499 |
| 5 | 0.870 | 0.500 | 0.738 | 0.526 | 0.550 |

From backend in a configured synthetic demo environment, run the following metered command five times with spending authorization. Omit the environment variable for offline checks.

```sh
POLICYLENS_LIVE_ISSUE7=1 python -m pytest -q -s tests/agents/test_copilot_workflow.py
```

This sample excludes OCR, analysis generation, workspace queue chat, concurrent load and browser rendering. Frontend stream parsing and Next.js forwarding were tested separately with synthetic events. Production latency and the cause of the [earlier browser delays](assessment-flow.md) remain unverified.
