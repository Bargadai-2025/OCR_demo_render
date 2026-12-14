/** Spot-check director identity on a Zarito-style document packet (no vitest). */
import { lookupPersonValue, resolveIdentities } from "../src/company/identity.js"

const RANJIT = "RANJITKUMAR KEDARPRASAD VERMA"
const MANJULA = "MANJULA ELEYDATH BHATTACHARJEE"
const PAN_RANJIT = "ABFPV3287L"
const PAN_MANJULA = "AUYPB1619A"
const DOB_MANJULA = "01/01/1980"
const DOB_RANJIT = "12/08/1985"

const view = {
  documents: [
    {
      type: "onboarding_form",
      pages: [{ page: 3, fields: { Name: MANJULA, "PAN Number": PAN_MANJULA, DOB: DOB_MANJULA } }],
      individuals: [],
    },
    {
      type: "moa",
      all_fields: {
        subscriber_details: {
          value: [{ name: "MANJULA ELEYDATH BHATTACHARJEE", din_pan_passport: PAN_MANJULA, address: "Mumbai" }],
        },
      },
      pdf_pages: [12],
    },
    {
      type: "aoa",
      all_fields: {
        Director: [
          { Name: MANJULA, "DIN/ PAN/ Passport No.": PAN_MANJULA, DOB: DOB_MANJULA, Address: "Mumbai" },
          { Name: RANJIT, "DIN/ PAN/ Passport No.": PAN_RANJIT, DOB: DOB_RANJIT, Address: "Kalyan" },
        ],
      },
      pdf_pages: [13],
    },
    {
      type: "gst",
      all_fields: {
        "Details of Managing Directors": [
          { Name: "RANJITKUMAR KEDARPRASAD VERMA", "Designation/Status": "DIRECTOR" },
        ],
      },
      pdf_pages: [24],
    },
    {
      type: "aadhaar",
      all_fields: {
        "name_hindi": "मनोजा एलेयदाथ भट्टाचार्जी",
        "name_english": "MANJULA ELEYDATH BHATTACHARJEE",
        "Aadhaar Number": "234523452345",
        "PAN Number": PAN_MANJULA,
        DOB: DOB_MANJULA,
      },
      pdf_pages: [30],
    },
    {
      type: "pan",
      all_fields: {
        Name: "KISHORE BHATTACHARJEE",
        "PAN Number": "AKFPM1234L",
        DOB: "15/06/1975",
      },
      pdf_pages: [31],
    },
  ],
}

const { byRole, people } = resolveIdentities(view)
const directorNames = byRole.directors.map((p) => p.name)
const ranjitCount = directorNames.filter((n) => n.toUpperCase().includes("RANJIT")).length
const manjulaDirector = byRole.directors.find((p) => p.name.includes("MANJULA"))
const hindiUnconfirmed = people.filter(
  (p) => !p.roles.length && p.names.some((n) => /[\u0900-\u097F]/.test(n)),
)

const errors = []
if (ranjitCount !== 1) errors.push(`Expected one RANJIT director, got ${ranjitCount}: ${JSON.stringify(directorNames)}`)
if (byRole.directors.length !== 2) errors.push(`Expected 2 directors, got ${byRole.directors.length}`)
if (byRole.unconfirmedKyc.length !== 1) {
  errors.push(`Expected one unconfirmed KYC (KISHORE), got ${byRole.unconfirmedKyc.length}`)
}
if (!manjulaDirector?.rows?.aadhaar) errors.push("MANJULA should have linked Aadhaar row")
const panName = lookupPersonValue(manjulaDirector, "pan", ["Full Name", "Name"])
const panNo = lookupPersonValue(manjulaDirector, "pan", ["PAN", "PAN Number"], "pan")
const aadhaarName = lookupPersonValue(manjulaDirector, "aadhaar", ["Full Name", "Name"])
const aadhaarNo = lookupPersonValue(manjulaDirector, "aadhaar", ["Aadhaar", "Aadhaar Number"])
const aadhaarDob = lookupPersonValue(manjulaDirector, "aadhaar", ["DOB", "Date of Birth"])
if (!panName?.includes("MANJULA")) errors.push(`PAN column Full Name: got ${panName}`)
if (panNo !== PAN_MANJULA) errors.push(`PAN column PAN: got ${panNo}`)
if (!aadhaarName?.includes("MANJULA")) errors.push(`Aadhaar column Full Name: got ${aadhaarName}`)
if (aadhaarNo !== "234523452345") errors.push(`Aadhaar column number: got ${aadhaarNo}`)
if (aadhaarDob !== DOB_MANJULA) errors.push(`Aadhaar column DOB: got ${aadhaarDob}`)
if (!manjulaDirector?.rows?.moa?.Name) errors.push("MANJULA should have MOA row from subscriber_details")
const ranjitDirector = byRole.directors.find((p) => p.name.toUpperCase().includes("RANJIT"))
if (!ranjitDirector?.rows?.gst?.Name) errors.push("RANJIT should have GST managing-director row")
if (hindiUnconfirmed.length) errors.push(`Hindi-only unconfirmed records: ${hindiUnconfirmed.map((p) => p.name).join(", ")}`)

if (errors.length) {
  console.error("FAIL\n" + errors.join("\n"))
  console.error("People:", people.map((p) => ({ id: p.id, name: p.name, roles: p.roles, docs: p.identityDocs.map((d) => d.type) })))
  process.exit(1)
}
console.log("PASS: directors deduped; Aadhaar linked; no Hindi-only identity rows")