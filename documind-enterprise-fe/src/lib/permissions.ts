import type { DocumentRecord, User } from "@/lib/types";

/**
 * Mirrors the backend's can_manage_document for the cases the client can see
 * (admin, owner, manager of the document's department), so buttons the API
 * would refuse are not shown. The API still checks every request.
 */
export function canManageDocument(user: User, document: DocumentRecord) {
  if (user.role === "admin" || document.owner.id === user.id) return true;
  return (
    user.role === "manager" &&
    !!user.department &&
    document.department.id === user.department.id
  );
}
