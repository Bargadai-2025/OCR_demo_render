import { derive } from "../dashboard/model.js"
import { deepPlainValue } from "../utils/display.js"

/** Demo IP / sourcer values shown after the operator opens a case (Next). Display-only. */
export const STATIC_CASE_PANELS = {
  amount: "5,00,000.00",
  valueDate: "02 Dec 2026",
  cheque: "004512",
  accountNumber: "50200098765432",
  accountName: "Zarito Data Solutions Private Limited",
  lgCode: "LG10482",
  lgName: "Sunita Deshmukh",
  lcCode: "LC20517",
  lcName: "Amit Kulkarni",
  branchCode: "BR0345",
  branchName: "Powai, Mumbai",
  manager: "Neha Iyer",
}

/** Readers for the Upload page side panel (company name, product facts, IP and sourcer cards). Read-only. */
const FETCHED_NAME_KEYS = new Set([
  "name",
  "companyname",
  "entityname",
  "nameofentity",
  "nameoftheentity",
  "nameofthecompany",
  "nameofthefirm",
])

function plainFetchedName(value) {
  const text = String(deepPlainValue(value) ?? "").trim()
  if (!text || text === "—" || text === "-" || /^n\/?a$/i.test(text)) return ""
  return text
}

function nameFromFieldMap(fields) {
  if (!fields || typeof fields !== "object") return ""
  const labeled = plainFetchedName(fields.Name)
  if (labeled) return labeled
  for (const [key, value] of Object.entries(fields)) {
    const compact = key.toLowerCase().replace(/[^a-z0-9]/g, "")
    if (!FETCHED_NAME_KEYS.has(compact)) continue
    const text = plainFetchedName(value)
    if (text) return text
  }
  return ""
}

/**
 * Company name the backend actually read.
 * Onboarding form entity pages map entity_name / company_name onto validation_view
 * entity_fields.Name. The upload filename stored on the case is not this value.
 */
export function fetchedCompanyName(app) {
  if (!app) return ""
  const documents = derive(app).view?.documents || app.result?.validation_view?.documents || []
  const form = documents.find((doc) => doc.type === "onboarding_form")
  const fromForm = nameFromFieldMap(form?.entity_fields)
  if (fromForm) return fromForm

  const fromEntity = nameFromFieldMap(app.result?.structured_onboarding?.entity?.fields)
  if (fromEntity) return fromEntity

  const fromExtract = nameFromFieldMap(app.extract?.fields)
  if (fromExtract) return fromExtract

  const resolved = derive(app).overview?.company
  const single = resolved?.values?.length === 1 ? resolved.values[0].value : resolved?.finalValue
  const text = plainFetchedName(single)
  if (text && !text.includes(" vs ")) return text
  return ""
}

function compactFieldKey(value) {
  return String(value || "").toLowerCase().replace(/[^a-z0-9]/g, "")
}

function readExactField(maps, aliases) {
  const wanted = new Set(aliases.map(compactFieldKey))
  for (const fields of maps) {
    if (!fields || typeof fields !== "object" || Array.isArray(fields)) continue
    for (const [key, value] of Object.entries(fields)) {
      if (!wanted.has(compactFieldKey(key))) continue
      const text = plainFetchedName(value)
      if (text) return text
    }
  }
  return ""
}

function fieldMaps(app) {
  const maps = []
  const view = derive(app).view
  const form = view?.documents?.find((doc) => doc.type === "onboarding_form")
  if (form?.entity_fields) maps.push(form.entity_fields)
  for (const page of form?.pages || []) {
    if (page?.fields) maps.push(page.fields)
  }
  if (form?.all_fields) maps.push(form.all_fields)
  const structured = app.result?.structured_onboarding
  if (structured?.onboarding_form?.fields) maps.push(structured.onboarding_form.fields)
  if (structured?.entity?.fields) maps.push(structured.entity.fields)
  if (app.extract?.fields) maps.push(app.extract.fields)
  for (const doc of view?.documents || []) {
    if (doc === form) continue
    if (doc.all_fields) maps.push(doc.all_fields)
    for (const page of doc.pages || []) {
      if (page?.fields) maps.push(page.fields)
    }
  }
  return maps
}

function splitProductScheme(value) {
  const text = plainFetchedName(value)
  if (!text) return { code: "", name: "" }
  const paren = text.match(/^(.*?)\s*\(([^)]+)\)\s*$/)
  if (paren && paren[1].trim() && paren[2].trim()) return { name: paren[1].trim(), code: paren[2].trim() }
  const parts = text.split(/\s*[/|–—-]\s*/).map((part) => part.trim()).filter(Boolean)
  if (parts.length >= 2 && parts[0].length <= 20) return { code: parts[0], name: parts.slice(1).join(" - ") }
  return { code: "", name: text }
}

/**
 * Sidebar facts from the verification payload.
 * CPC Number is shown only when a field by that name was read.
 * Product type is the form's Type of Account (or an explicit Product Type).
 * Product code and name come from Product/Scheme Name & Code.
 * Entity type is Constitution of Business. CIN is cin_llpin / CIN.
 * Missing reads stay blank so the screen can keep the "-" placeholder.
 */
export function sidebarFacts(app) {
  const blank = { cpc: "", productType: "", productCode: "", productName: "", entityType: "", cin: "" }
  if (!app?.result && !app?.extract) return blank
  const maps = fieldMaps(app)
  const scheme = readExactField(maps, ["Product/Scheme Name & Code", "product_scheme", "product scheme"])
  const split = splitProductScheme(scheme)
  return {
    cpc: readExactField(maps, ["CPC Number", "CPC No", "CPC No.", "cpc_number", "cpc"]),
    productType: readExactField(maps, ["Product Type", "product_type"]) || readExactField(maps, ["Type of Account", "type_of_account", "account_type"]),
    productCode: readExactField(maps, ["Product Code", "product_code"]) || split.code,
    productName: readExactField(maps, ["Product Name", "product_name"]) || split.name,
    entityType: readExactField(maps, ["Entity Type", "Type of Entity", "Constitution of Business", "Constitution", "constitution"]),
    cin: readExactField(maps, ["CIN", "CIN/LLPIN", "cin_llpin", "Corporate Identity Number (CIN)", "Corporate Identity Number"]),
  }
}

function splitLabeled(value) {
  const text = plainFetchedName(value)
  if (!text) return { code: "", name: "" }
  const paren = text.match(/^(.*?)\s*\(([^)]+)\)\s*$/)
  if (paren && paren[1].trim() && paren[2].trim()) return { name: paren[1].trim(), code: paren[2].trim() }
  const parts = text.split(/\s*[/|–—-]\s*/).map((part) => part.trim()).filter(Boolean)
  if (parts.length >= 2 && parts[0].length <= 20) return { code: parts[0], name: parts.slice(1).join(" ") }
  const lead = text.match(/^(\d[\dA-Za-z-]{1,16})\s+(.+)$/)
  if (lead) return { code: lead[1], name: lead[2] }
  if (/^\d[\d\s-]*$/.test(text)) return { code: text, name: "" }
  return { code: "", name: text }
}

/**
 * IP and sourcer cards.
 * Amount, cheque number, and account no./name are the initial-funding fields.
 * Branch code and name come from Branch Name & Code.
 * Value date, LG, LC, and branch manager are shown only when a field by that name was read.
 */
export function sidebarPanels(app) {
  const blank = {
    amount: "",
    valueDate: "",
    cheque: "",
    accountNumber: "",
    accountName: "",
    lgCode: "",
    lgName: "",
    lcCode: "",
    lcName: "",
    branchCode: "",
    branchName: "",
    manager: "",
  }
  if (!app?.result && !app?.extract) return blank
  const maps = fieldMaps(app)
  const account = splitLabeled(readExactField(maps, ["Account No. and Name", "Account Number/Name", "Account No and Name", "account_no_and_name"]))
  const branch = splitLabeled(readExactField(maps, ["Branch Name & Code", "Branch Name and Code", "branch_name_code"]))
  return {
    amount: readExactField(maps, ["Amount", "Initial Funding Amount", "initial_funding_amount", "funding_amount"]),
    valueDate: readExactField(maps, ["Value Date", "Value date", "value_date"]),
    cheque: readExactField(maps, ["Cheque No.", "Cheque No", "Cheque Number", "cheque_no", "cheque_number"]),
    accountNumber: readExactField(maps, ["Account Number", "Account No.", "Account No", "account_number"]) || account.code,
    accountName: readExactField(maps, ["Account Name", "account_name"]) || account.name,
    lgCode: readExactField(maps, ["LG Code", "lg_code"]),
    lgName: readExactField(maps, ["LG Name", "LG name", "lg_name"]),
    lcCode: readExactField(maps, ["LC Code", "lc_code"]),
    lcName: readExactField(maps, ["LC Name", "LC name", "lc_name"]),
    branchCode: readExactField(maps, ["Branch Code", "branch_code"]) || branch.code,
    branchName: readExactField(maps, ["Branch Name", "branch_name"]) || branch.name,
    manager: readExactField(maps, ["Branch Manager Name", "Branch Manager name", "Branch Manager", "branch_manager"]),
  }
}
