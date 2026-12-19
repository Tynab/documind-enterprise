"use client";

import { Building2, Plus } from "lucide-react";
import { FormEvent, useState } from "react";

import { apiFetch, getErrorMessage } from "@/lib/api";
import type { Department } from "@/lib/types";

/** Admin list of departments with a small form to add one. */
export function DepartmentsPanel({
  departments,
  onChanged,
}: {
  departments: Department[];
  onChanged: (departments: Department[]) => void;
}) {
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [color, setColor] = useState("#1f6f5f");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (saving) return;
    setSaving(true);
    setError("");
    try {
      await apiFetch<Department>("/departments", {
        method: "POST",
        body: JSON.stringify({ code: code.trim().toUpperCase(), name: name.trim(), color }),
      });
      onChanged(await apiFetch<Department[]>("/departments"));
      setCode("");
      setName("");
    } catch (caught) {
      setError(getErrorMessage(caught));
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="panel departments-panel" aria-labelledby="departments-title">
      <div className="panel-heading">
        <div><span className="panel-kicker">Cơ cấu tổ chức</span><h2 id="departments-title">Phòng ban</h2></div>
      </div>
      <ul className="department-list">
        {departments.map((department) => (
          <li key={department.id}>
            <i style={{ backgroundColor: department.color }} aria-hidden="true" />
            <strong>{department.name}</strong>
            <span>{department.code}</span>
          </li>
        ))}
      </ul>
      <form className="department-form" onSubmit={submit}>
        <Building2 size={17} aria-hidden="true" />
        <input
          required
          value={code}
          onChange={(event) => setCode(event.target.value)}
          placeholder="Mã, ví dụ IT"
          aria-label="Mã phòng ban"
          pattern="[A-Za-z0-9_\-]{2,50}"
          maxLength={50}
        />
        <input
          required
          minLength={2}
          maxLength={255}
          value={name}
          onChange={(event) => setName(event.target.value)}
          placeholder="Tên phòng ban"
          aria-label="Tên phòng ban"
        />
        <input type="color" value={color} onChange={(event) => setColor(event.target.value)} aria-label="Màu phòng ban" />
        <button className="secondary-button" disabled={saving}><Plus size={16} /> Thêm phòng ban</button>
      </form>
      {error && <div className="notice error" role="alert">{error}</div>}
    </section>
  );
}
