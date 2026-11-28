export { API_BASE, ApiError, apiFetch, getAuthToken } from "@/lib/api/client";
export { getDocuments, deleteDocument, assignDocumentToCollection } from "@/lib/api/documents";
export { uploadDocuments } from "@/lib/api/upload";
export { streamQuery } from "@/lib/api/query";
export { getCollections, createCollection, deleteCollection } from "@/lib/api/collections";
export { getHealth } from "@/lib/api/health";
export { listJobs, getJob, pollJob } from "@/lib/api/jobs";
export { getStats, authMe, login, register, logout } from "@/lib/api/observability";
