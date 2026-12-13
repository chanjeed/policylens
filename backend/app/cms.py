"""Demo review prompts tied to specific, locally supplied Medicare LCD editions.

Each set covers a selected indication. Reviewers must check the source for
jurisdiction, alternatives and exclusions. LCD-* identifiers only route demo cases.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from hashlib import sha256
import logging
from pathlib import Path


@dataclass(frozen=True)
class LocalDetermination:
    filename: str
    digest: str
    effective_date: str  # Revision effective date from the PDF.
    service_type: str
    scope: str
    limitations: str
    criteria: tuple[tuple[int, str, str], ...]  # PDF page, review prompt, supporting record.


DOCUMENTS = (
    LocalDetermination(
        "L33274_v43_Botulinum_Toxins.pdf",
        "74ad0edc8d4e5b2d7d34dc0e43f13cc4a0f69fa139a1dc0fc57ec4dec63d3112",
        "2025-11-09", "medication",
        "OnabotulinumtoxinA for chronic anal fissure.",
        "Products have different indications. Check the specific formulation and exclusions.",
        (
            (5, "The request identifies onabotulinumtoxinA for chronic anal fissure.", "treatment request"),
            (5, "Conservative or drug treatment yielded an inadequate response.", "treatment history"),
        ),
    ),
    LocalDetermination(
        "L33312_v40_Wheelchair_Seating.pdf",
        "10a4e9e404547a167317695d27319e0aa7d9ee259118a973a1c1dfb41ced2c29",
        "2025-10-01", "equipment",
        "Wheelchair positioning cushions and accessories.",
        "Separate rules apply to skin protection, combined cushions and custom seating.",
        (
            (6, "The covered wheelchair is manual or powered with sling or solid seating.", "wheelchair assessment"),
            (6, "The seating assessment identifies significant postural asymmetry.", "seating assessment"),
        ),
    ),
    LocalDetermination(
        "L33558_v33_Cataract_Extraction.pdf",
        "db66773f117137822e837abf21ae8acbbed2e97f95e1869e32690187bcf5d57c",
        "2026-04-01", "surgery",
        "Extraction for symptomatic cataract affecting daily activities.",
        "Check other indications and assess medical necessity for each eye separately.",
        (
            (6, "Symptoms limit activities despite tolerable glasses or contacts.", "visual function history"),
            (6, "The exam rules out another eye disease as the primary cause of vision loss.", "eye examination"),
            (7, "The clinician considered acuity, daily function and eye findings.", "ophthalmology note"),
        ),
    ),
    LocalDetermination(
        "L33718_v52_PAP_Devices_for_Obstructive_Sleep_Apnea.pdf",
        "854a916a10ae81d4b084542aa64522ff125c8ca39b4d380c96099e8d25e23946",
        "2024-01-01", "equipment",
        "Initial continuous positive airway pressure for obstructive sleep apnea.",
        "Other devices and continued coverage require additional review.",
        (
            (6, "The treating practitioner evaluated apnea in person before testing.", "pre-test assessment"),
            (6, "The study meets both AHI or RDI and event count thresholds, with qualifying symptoms "
                "or comorbidities when required.", "sleep study"),
            (6, "The supplier taught the patient or caregiver device use and care.", "supplier instruction record"),
        ),
    ),
    LocalDetermination(
        "L33797_v50_Oxygen_and_Oxygen_Equipment.pdf",
        "a5f7c17d0cff5ff27d079ff52ae4093925343cdfdf0d3324f612994003425159",
        "2023-04-01", "equipment",
        "Initial home oxygen for Group I at rest while awake.",
        "Separate pathways cover sleep, exertion and other qualification groups.",
        (
            (5, "The treating practitioner ordered and reviewed a qualifying blood gas study "
                "at the time of need.", "test order and review"),
            (5, "On room air at rest while awake, arterial oxygen pressure is at most 55 mm Hg "
                "or oxygen saturation at most 88 percent.", "blood gas or oximetry report"),
            (5, "Home oxygen is expected to improve the condition.", "clinical assessment"),
        ),
    ),
    LocalDetermination(
        "L33906_v75_Epidural_Steroid_Injections_for_Pain_Management.pdf",
        "bb608aa2125b395d4067aebf4af4c12ce5023ecdca20e657ac5d2df9a031787f",
        "2026-04-09", "procedure",
        "Initial epidural steroid injection for radicular pain due to spinal stenosis.",
        "Check image guidance, rehabilitation and procedure limits. Repeat injections have separate rules.",
        (
            (5, "History, exam and imaging agree on the cause of radicular pain.", "evaluation and imaging"),
            (5, "Severe symptoms impair function or quality of life and the record includes "
                "a baseline pain or function score.", "baseline assessment"),
            (6, "Pain persisted at least four weeks and noninvasive care was intolerable "
                "or failed over four weeks.", "conservative care history"),
        ),
    ),
    LocalDetermination(
        "L34220_v40_Lumbar_MRI.pdf",
        "97b0bf7461d97ec48b9db7e8af53ddb9583316babd99db37ba166cc200f495b1",
        "2025-10-23", "imaging",
        "Lumbar MRI for uncomplicated low back pain without red flags.",
        "Review red flags separately. Check for duplicate imaging and other limitations.",
        (
            (9, "History and exam show no red flags for an emergency.", "history and examination"),
            (9, "Symptoms persisted despite at least four weeks of conservative care.", "treatment history"),
            (10, "The MRI findings will affect a treatment decision.", "treatment plan"),
        ),
    ),
    LocalDetermination(
        "L34428_v93_Outpatient_Physical_Therapy.pdf",
        "150387f1f170feb48dded9e34f9bfc19c7976b4dca2fb4718aac13fe21e80c5d",
        "2023-05-18", "therapy",
        "Skilled outpatient physical therapy.",
        "Review maintenance programs and modality-specific guidance separately.",
        (
            (6, "Care requires a licensed physical therapist's skills or supervision.", "therapy evaluation"),
            (7, "The written plan links goals to treatment type, frequency and duration.", "therapy plan"),
            (7, "The record provides objective measures of functional limitations.", "functional assessment"),
        ),
    ),
    LocalDetermination(
        "L36575_v21_Total_Knee_Arthroplasty.pdf",
        "900f4daa6b2243f6d0dc6b55755a4a0e77a3c05efad4bcff3d775c1bb583a5b9",
        "2025-11-06", "surgery",
        "Primary total knee arthroplasty for advanced joint disease.",
        "Check contraindications on page 9. Partial replacement falls outside this indication.",
        (
            (7, "Imaging supports advanced disease of the knee joint.", "imaging report"),
            (7, "Trauma or arthritis causes knee pain or functional disability.", "orthopedic assessment"),
            (7, "The record explains why nonsurgical care failed or was unsuitable.", "preoperative history"),
        ),
    ),
    LocalDetermination(
        "L37228_v24_Wound_Care.pdf",
        "9aff7409e056ddcb998185e37393144757945ab1d8ac31663e40e2ea716bf61e",
        "2025-03-27", "therapy",
        "Follow-up selective debridement of a localized wound or ulcer.",
        "Check the wound type and stage. Routine cleansing alone does not qualify.",
        (
            (6, "The medical record identifies a wound type covered by the LCD.", "wound assessment"),
            (7, "A physician ordered selective debridement of nonviable tissue.", "physician order"),
            (8, "Follow-up shows measurable healing or a revised plan for poor healing.", "wound progress note"),
        ),
    ),
)


def cms_policies(root: Path) -> Iterator[tuple[Path, dict]]:
    """Seed only known PDF editions whose pages match the review prompts."""
    for document in DOCUMENTS:
        path = root / "lcd_pdf" / document.filename
        if not path.is_file():
            continue
        if sha256(path.read_bytes()).hexdigest() != document.digest:
            logging.getLogger(__name__).warning("Skipping changed LCD edition %s. Upload for review.", path.name)
            continue
        policy_id, version, title = path.stem.split("_", 2)
        yield path, {
            "source": "cms",
            "policy_id": policy_id,
            "version": version.removeprefix("v"),
            "title": title.replace("_", " "),
            "plan_id": "MEDICARE",
            "service_codes": [f"LCD-{policy_id}"],
            "service_type": document.service_type,
            "effective_date": document.effective_date,
            "scope": document.scope,
            "limitations": document.limitations,
            "criteria": [
                {
                    "id": f"{policy_id}-C{index}",
                    "text": text,
                    "page": page,
                    "required_documents": [record],
                    "supporting_pages": [],
                    "any_of": [],
                }
                for index, (page, text, record) in enumerate(document.criteria, 1)
            ],
        }
