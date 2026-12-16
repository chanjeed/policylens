# How does a request reach a reviewer?

**Current prototype · Synthetic records only.** The web application and background processing share one host. Staff can check the queue while the worker reads a document.

![Current deployment showing the browser, API, shared database and separate analysis worker](assets/current.png)

1. **Receive.** The API records the submission, receipt time and work to be done.
2. **Check.** The worker reads scanned pages and matches evidence to a policy version. The reviewer checks uncertain fields and possible duplicates.
3. **Decide.** A qualified reviewer checks the cited pages and signs. Only a physician may deny or partially approve a request. High-cost cases require a second physician.

In one synthetic test, a repeated fax kept the original receipt, but the matching portal submission remained separate. Staff still need to check possible duplicates.

[Evidence example](ai-design.md) · [Access to originals](security.md) · [Proposed deployment](production.md)
