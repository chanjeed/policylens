"""English passage retrieval fixtures for the synthetic Demo Health policies.

Each packet is a fictional chart inspired by the corresponding policy in
dataset/synthetic_policies/policy_manifest.json. Each passage represents a
separate page. The named pages in each question are exhaustive direct evidence,
including explicit denials and conflicting accounts. An empty tuple means no
page answers the question. These labels do not establish clinical eligibility.

Keep a whole policy together if partitioning the benchmark. Questions about
one packet share the same pages, in independently permuted order.
"""

from random import Random


# Page keys are for auditing labels only. Neither keys nor categories are
# included in the text passed to a retriever.
_PACKETS = {
    "SYN-001": (
        {
            "order": "Signed today. Please obtain MR imaging of the lower back without contrast.",
            "prior": "An earlier order for cervical MRI was cancelled last spring.",
            "course": "Since this flare began, PT and oral analgesics have run for only 3 weeks.",
            "history": "A separate lumbar episode last year resolved after 8 weeks of conservative care.",
            "exam": "Today the right foot drags. Ankle dorsiflexion has fallen from 5/5 to 3/5 since Monday.",
            "sensory": "Numbness in the right calf has become more noticeable this week.",
            "plan": "The therapist recommends a further six weeks of supervised exercise.",
            "files": "Intake logged the enclosed summary of nonoperative treatment.",
            "blank": "MRI checklist template. Specify duration of care and any progressive motor deficit.",
            "old_exam": "At discharge last year there was no leg weakness.",
        },
        [
            ("order", "abbreviation", "Which spinal MRI did the clinician request today?", ("order",)),
            ("duration", "time", "Has conservative care lasted six weeks for this flare?", ("course",)),
            ("exception", "alternative", "Is there new or worsening motor weakness this episode?", ("exam",)),
            ("pathways", "multi_page", "Find both current treatment duration and any loss of muscle power.", ("course", "exam")),
            ("attachment", "paraphrase", "Was a conservative care summary submitted?", ("files",)),
            ("absent", "unanswerable", "What were the findings on the current lumbar MRI?", ()),
        ],
    ),
    "SYN-002": (
        {
            "order": "Signed referral for removal of the cloudy lens in the left eye.",
            "laser": "Right eye laser treatment after cataract surgery was completed last year.",
            "reading": "At home, blurred print now prevents reading the instructions on medicine bottles.",
            "driving": "The patient denies any trouble driving at night despite the glare.",
            "old": "At last year's visit the patient read small labels without difficulty.",
            "report": "The intake clerk found no visual assessment report in this submission.",
            "future": "Visual assessment report to be sent after the next clinic appointment.",
            "template": "Daily activities checklist. Ask about driving, reading and household chores.",
            "acuity": "Distance acuity with correction today was 20/50 OS and 20/25 OD.",
            "family": "Mother stopped driving at night following a decline in vision.",
        },
        [
            ("order", "paraphrase", "Which eye is referred for cataract extraction?", ("order",)),
            ("activity", "time", "Does reduced vision currently affect reading medication labels?", ("reading",)),
            ("driving", "negation", "Does the patient report difficulty with nighttime driving?", ("driving",)),
            ("function", "multi_page", "Find current functional accounts for both reading and driving.", ("reading", "driving")),
            ("attachment", "negation", "Is a visual assessment report present in the packet?", ("report",)),
            ("absent", "unanswerable", "Which date was booked for the left cataract procedure?", ()),
        ],
    ),
    "SYN-003": (
        {
            "order": "Orthopedics requests R TKA at the next available opening.",
            "left": "The left knee replacement was performed two years ago.",
            "weeks": "Right knee rehab log closes today with seven full weeks of nonsurgical treatment.",
            "counter": "Today's surgeon letter instead records nine completed weeks of conservative care for the right knee.",
            "other": "Left knee pain improved after eight weeks of nonsurgical management.",
            "plan": "Plan for eight weeks of home exercises after the proposed operation.",
            "brace": "Right knee brace issued at the first visit. No falls since then.",
            "files": "Attachment register includes the knee evaluation signed by orthopedics.",
            "request": "Fax cover asks staff to obtain a knee assessment report.",
            "hip": "Right hip arthroplasty was discussed but deferred.",
        },
        [
            ("order", "abbreviation", "What side is requested for total knee arthroplasty?", ("order",)),
            ("threshold", "multi_page", "Has nonsurgical care for the right knee reached eight completed weeks?", ("weeks", "counter")),
            ("log", "time", "How long did the rehab log record for right knee treatment?", ("weeks",)),
            ("surgeon", "distractor", "What duration of right knee care does the surgeon's letter claim?", ("counter",)),
            ("attachment", "paraphrase", "Was the knee assessment report submitted?", ("files",)),
            ("absent", "unanswerable", "What brand of right knee implant did the surgeon select?", ()),
        ],
    ),
    "SYN-004": (
        {
            "order": "Please authorize a lumbar ESI for this episode, per pain service.",
            "history": "Prior episode. Pain radiated below the right knee into the ankle.",
            "today": "Today the ache travels from the right buttock to the thigh and stops above the kneecap.",
            "tingling": "Pins and needles extend to the right toes on standing.",
            "left": "Current left leg pain shoots down the back of the calf to the heel.",
            "knee": "Right knee films show mild degenerative change.",
            "checklist": "Referral form asks whether leg pain radiates below the knee.",
            "files": "The spine examination note was omitted from the fax, according to intake.",
            "old_order": "Right knee steroid injection was performed in January.",
            "plan": "Clinic staff will prepare a copy of the spine exam next week.",
        },
        [
            ("order", "abbreviation", "Is an epidural steroid injection requested?", ("order",)),
            ("right", "negation", "Does right leg pain currently extend below the knee?", ("today",)),
            ("left", "paraphrase", "How far does the left-sided pain radiate now?", ("left",)),
            ("both", "multi_page", "Find the present extent of pain down each leg.", ("today", "left")),
            ("attachment", "negation", "Did the fax include the spinal examination?", ("files",)),
            ("absent", "unanswerable", "What dose is ordered for the lumbar epidural injection?", ()),
        ],
    ),
    "SYN-006": (
        {
            "order": "Sleep clinic prescription this visit. Start auto-titrating PAP at home.",
            "test": "Final interpretation of the attended laboratory PSG confirms OSA.",
            "old": "Home sleep study last year was inconclusive for obstructive sleep apnea.",
            "future": "A repeat home sleep study is scheduled for next month.",
            "symptoms": "Partner describes loud snoring and pauses in breathing overnight.",
            "files": "Fax index lists the full polysomnography report as enclosed.",
            "mask": "At fitting the nasal interface leaked. A full-face mask sealed well.",
            "device": "A loaner oxygen concentrator was returned last week.",
            "screen": "Screening questionnaire suggests high risk of obstructive sleep apnea.",
            "family": "Brother uses fixed pressure CPAP for sleep apnea.",
        },
        [
            ("order", "abbreviation", "Which positive airway pressure device was prescribed at this visit?", ("order",)),
            ("result", "abbreviation", "Does a completed in-lab sleep study support obstructive sleep apnea?", ("test",)),
            ("prior", "time", "What was the result of last year's home sleep test?", ("old",)),
            ("studies", "multi_page", "Compare the completed home and laboratory sleep test conclusions.", ("old", "test")),
            ("attachment", "paraphrase", "Did the fax include the sleep study report?", ("files",)),
            ("absent", "unanswerable", "How many apneas per hour were counted during polysomnography?", ()),
        ],
    ),
    "SYN-007": (
        {
            "order": "Pulmonary clinic requests a stationary O2 concentrator for home use.",
            "morning": "This morning's review. First reading qualifies and was obtained at rest.",
            "evening": "This evening's reviewer marks the second resting value as nonqualifying.",
            "walk": "Two qualifying oxygen measurements were recorded during the walk test.",
            "sleep": "Overnight oximetry was deferred until next month.",
            "past": "A previous admission had two qualifying measurements at rest.",
            "files": "Intake confirms receipt of the supplemental oxygen evaluation report.",
            "guide": "Blank reviewer worksheet. Mark two qualifying measurements obtained at rest.",
            "plan": "Respiratory therapy will repeat the resting oxygen measurements tomorrow.",
            "travel": "The patient asked about renting a portable oxygen unit for travel.",
        },
        [
            ("order", "abbreviation", "What home oxygen equipment did the clinician order?", ("order",)),
            ("pair", "multi_page", "Did both of today's resting measurements qualify per review?", ("morning", "evening")),
            ("second", "negation", "Did the reviewer accept the second measurement at rest?", ("evening",)),
            ("walk", "distractor", "How many readings qualified during exercise?", ("walk",)),
            ("attachment", "paraphrase", "Was the oxygen assessment report received?", ("files",)),
            ("absent", "unanswerable", "What numerical oxygen saturation was recorded this morning?", ()),
        ],
    ),
    "SYN-008": (
        {
            "order": "Rehab physician requests a custom seat for the manual chair.",
            "previous": "Old cushion caused pressure at the tailbone by noon every day.",
            "current": "With the cushion in use now, the same sore spot over the coccyx returns by lunchtime.",
            "trial": "During a brief clinic trial the proposed air pad eliminated the discomfort.",
            "posture": "The current backrest keeps the trunk upright without lateral supports.",
            "repair": "The vendor replaced the wheelchair brakes yesterday.",
            "files": "Seating specialist's evaluation was missing when the packet arrived.",
            "check": "Supplier checklist asks about seating problems on the current cushion.",
            "transport": "Car seat padding improved comfort during long trips.",
            "plan": "A new wheelchair seating assessment is booked for next Thursday.",
        },
        [
            ("order", "paraphrase", "What wheelchair seating change did rehab prescribe?", ("order",)),
            ("current", "time", "Does discomfort persist on the current cushion?", ("current",)),
            ("trial", "distractor", "What happened to pain on the trial cushion?", ("trial",)),
            ("course", "multi_page", "Compare tailbone symptoms with the old and current cushions.", ("previous", "current")),
            ("attachment", "negation", "Was the seating assessment provided at intake?", ("files",)),
            ("absent", "unanswerable", "How wide in inches is the current wheelchair seat?", ()),
        ],
    ),
    "SYN-009": (
        {
            "order": "Clinician referral for outpatient care of the left heel ulcer.",
            "first": "Initial visit. Left heel defect measured 3 by 2 cm after cleaning.",
            "second": "Return visit one week later. L heel dimensions now 2.5 by 2 cm.",
            "other": "Right heel wound was measured at two visits before it healed last year.",
            "supplies": "Foam dressings measure 10 by 10 cm and are changed daily.",
            "plan": "At the next visit measure the left heel wound and photograph the edges.",
            "files": "The wound assessment report accompanies the referral.",
            "photo": "Undated image of the left heel lacks a scale.",
            "ankle": "Ankle circumference measured bilaterally for compression stockings.",
            "billing": "Two wound care visits were billed for the right shin.",
        },
        [
            ("order", "paraphrase", "Which wound is the outpatient referral for?", ("order",)),
            ("visits", "multi_page", "Was the left heel wound measured on two separate visits?", ("first", "second")),
            ("baseline", "time", "What was the initial size of the left heel ulcer?", ("first",)),
            ("followup", "abbreviation", "What were the repeat left heel wound measurements?", ("second",)),
            ("attachment", "distractor", "Is the wound assessment included in the packet?", ("files",)),
            ("absent", "unanswerable", "What depth was recorded for the ulcer on the left heel?", ()),
        ],
    ),
    "SYN-010": (
        {
            "order": "Please authorize outpatient PT twice weekly for gait retraining.",
            "goal": "By discharge the patient will walk 150 ft with a cane and no physical assistance.",
            "baseline": "At intake the patient walked 40 feet using a rolling walker and one helper.",
            "prior": "Last year's mobility goal was independent walking for 300 feet.",
            "ot": "OT target for dressing is to fasten four buttons in a minute.",
            "wish": "The patient hopes to feel more confident going outdoors.",
            "files": "Fax log confirms that the physical therapist's plan of care was received.",
            "training": "Caregiver practiced folding the walker and loading it into the car.",
            "template": "Therapy plan form asks for a measurable mobility goal and baseline.",
            "previous": "Inpatient therapy concluded on transfer to the outpatient clinic.",
        },
        [
            ("order", "abbreviation", "How often is outpatient physical therapy requested?", ("order",)),
            ("target", "paraphrase", "What measurable ambulation goal is set for discharge?", ("goal",)),
            ("baseline", "time", "What distance could the patient walk at the current intake?", ("baseline",)),
            ("change", "multi_page", "Compare the intake and intended discharge walking distances and aids.", ("baseline", "goal")),
            ("attachment", "distractor", "Is the PT plan of care on file?", ("files",)),
            ("absent", "unanswerable", "What target time was set for climbing a flight of stairs?", ()),
        ],
    ),
    "SYN-011": (
        {
            "order": "Signed imaging request for MR of the right shoulder.",
            "initial": "At presentation, right shoulder pain prevented lifting a plate to the top shelf.",
            "repeat": "At review today, still unable to reach overhead with the right arm due to shoulder pain.",
            "left": "At follow-up the left shoulder has full painless movement.",
            "rest": "Right shoulder no longer hurts at rest per today's visit.",
            "future": "Recheck shoulder function at follow-up in four weeks.",
            "files": "No shoulder examination report was included with this submission.",
            "prior": "Left shoulder MRI was requested last year after a fall.",
            "form": "Blank form. Document persistent shoulder functional limitation at follow-up.",
            "films": "A copy of the right shoulder radiograph report is attached.",
        },
        [
            ("order", "abbreviation", "Which shoulder is named in the new MRI order?", ("order",)),
            ("review", "time", "Does right shoulder function remain limited at follow-up?", ("repeat",)),
            ("rest", "negation", "Does the right shoulder still hurt at rest?", ("rest",)),
            ("change", "multi_page", "Find right arm overhead limitations at presentation and on reassessment.", ("initial", "repeat")),
            ("attachment", "negation", "Was the shoulder exam report enclosed?", ("files",)),
            ("absent", "unanswerable", "What angle of active right shoulder abduction was measured today?", ()),
        ],
    ),
    "SYN-014": (
        {
            "order": "Sleep specialist orders HSAT for evaluation at home.",
            "partner": "Spouse recounts repeated spells when the patient stopped breathing in bed last night.",
            "patient": "On this morning's questionnaire the patient denied anyone had seen breathing pauses during sleep.",
            "snoring": "Roommate reports loud snoring from the neighboring bedroom.",
            "family": "Patient observed breathing pauses in a sibling during a family trip.",
            "old": "At last year's interview the patient slept alone with no overnight observer.",
            "files": "Sleep clinic evaluation report is attached to the submission.",
            "plan": "Laboratory polysomnography may follow if home testing is inconclusive.",
            "form": "Ask whether pauses in breathing during sleep were witnessed.",
            "awake": "Dyspnea during daytime exercise has improved.",
        },
        [
            ("order", "abbreviation", "Is a home sleep apnea test being requested?", ("order",)),
            ("witness", "multi_page", "Do current accounts agree about witnessed breathing pauses while asleep?", ("partner", "patient")),
            ("partner", "paraphrase", "What did the spouse notice about respiration overnight?", ("partner",)),
            ("patient", "negation", "What does the patient's questionnaire say about observed apneas?", ("patient",)),
            ("attachment", "distractor", "Has the sleep evaluation report been submitted?", ("files",)),
            ("absent", "unanswerable", "What was the apnea index on the requested home study?", ()),
        ],
    ),
    "SYN-018": (
        {
            "order": "Pulmonologist requests a nebulizer for treatments in the home.",
            "before": "At the start of today's session the patient could not coordinate the inhaler with a breath.",
            "teaching": "Respiratory therapist demonstrated correct handheld technique while the patient watched today.",
            "after": "During today's return demonstration after coaching, the patient still mistimed MDI actuation.",
            "family": "The caregiver easily operated the handheld device after instruction.",
            "old": "Patient used an inhaler correctly at last year's clinic visit.",
            "guide": "Checklist. Record difficulty using the existing handheld device after observed instruction.",
            "files": "Intake notes that the device technique assessment was left out of the packet.",
            "plan": "Another inhaler teaching session is booked in two weeks.",
            "travel": "A portable compressor was discussed for a possible future trip.",
        },
        [
            ("order", "paraphrase", "Which respiratory device did the specialist prescribe for home therapy?", ("order",)),
            ("after", "abbreviation", "Did the patient use the metered dose inhaler correctly after coaching today?", ("after",)),
            ("before", "time", "What inhaler problem was present before today's teaching?", ("before",)),
            ("teaching", "multi_page", "Find the therapist's demonstration and the patient's subsequent device performance.", ("teaching", "after")),
            ("attachment", "negation", "Was the device technique assessment included?", ("files",)),
            ("absent", "unanswerable", "How many times per day was home nebulization prescribed?", ()),
        ],
    ),
}


def cases() -> list[dict]:
    """Return fresh packets with zero-based gold indices after shuffling."""
    result = []
    for policy, (pages, questions) in _PACKETS.items():
        for name, category, query, evidence in questions:
            case_id = f"{policy}-{name}"
            order = list(pages)
            Random(case_id).shuffle(order)
            result.append({
                "id": case_id,
                "category": category,
                "query": query,
                "passages": [pages[key] for key in order],
                "relevant": sorted(order.index(key) for key in evidence),
            })
    return result
