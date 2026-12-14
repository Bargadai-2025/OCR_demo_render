const DB_NAME = "ca-onboarding-operations"
const DB_VERSION = 1
const APPS = "applications"
const FILES = "files"
const PROFILE_KEY = "ca-onboarding-operator"

let dbPromise = null

function openDb() {
  if (dbPromise) return dbPromise
  dbPromise = new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, DB_VERSION)
    request.onupgradeneeded = () => {
      const db = request.result
      if (!db.objectStoreNames.contains(APPS)) db.createObjectStore(APPS, { keyPath: "id" })
      if (!db.objectStoreNames.contains(FILES)) db.createObjectStore(FILES)
    }
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })
  return dbPromise
}

async function run(storeName, mode, action) {
  const db = await openDb()
  return new Promise((resolve, reject) => {
    const transaction = db.transaction(storeName, mode)
    const request = action(transaction.objectStore(storeName))
    transaction.oncomplete = () => resolve(request?.result)
    transaction.onerror = () => reject(transaction.error)
    transaction.onabort = () => reject(transaction.error)
  })
}

export function loadApplications() {
  return run(APPS, "readonly", (store) => store.getAll()).then((items) => items || [])
}

export function saveApplication(app) {
  return run(APPS, "readwrite", (store) => store.put(app))
}

export function deleteApplication(appId) {
  return Promise.all([
    run(APPS, "readwrite", (store) => store.delete(appId)),
    run(FILES, "readwrite", (store) => store.delete(appId)),
  ])
}

/** Files are kept so a case can be re-verified after a reload. */
export function saveFiles(appId, files) {
  return run(FILES, "readwrite", (store) => store.put(files, appId))
}

export function loadFiles(appId) {
  return run(FILES, "readonly", (store) => store.get(appId)).then((items) => items || [])
}

export async function clearAll() {
  await run(APPS, "readwrite", (store) => store.clear())
  await run(FILES, "readwrite", (store) => store.clear())
}

const DEFAULT_PROFILE = { name: "Operations user", role: "Operations Employee" }

export function loadProfile() {
  try {
    const saved = JSON.parse(localStorage.getItem(PROFILE_KEY) || "null")
    return saved?.name ? { ...DEFAULT_PROFILE, ...saved } : DEFAULT_PROFILE
  } catch {
    return DEFAULT_PROFILE
  }
}

export function saveProfile(profile) {
  localStorage.setItem(PROFILE_KEY, JSON.stringify(profile))
}
