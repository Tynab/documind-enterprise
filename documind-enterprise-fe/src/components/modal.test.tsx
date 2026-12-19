// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Modal } from "./modal";

describe("Modal", () => {
  afterEach(cleanup);

  it("focuses the first field and closes on Escape", () => {
    const onClose = vi.fn();
    render(
      <Modal titleId="t" eyebrow="Tài khoản mới" title="Thêm nhân viên" onClose={onClose}>
        <input aria-label="Họ tên" />
        <button>Lưu</button>
      </Modal>,
    );
    expect(document.activeElement).toBe(screen.getByLabelText("Họ tên"));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("keeps Tab inside the dialog", () => {
    render(
      <Modal titleId="t" eyebrow="x" title="y" onClose={() => undefined}>
        <input aria-label="Ô" />
        <button>Lưu</button>
      </Modal>,
    );
    const save = screen.getByText("Lưu");
    save.focus();
    fireEvent.keyDown(document, { key: "Tab" });
    expect(document.activeElement).toBe(screen.getByLabelText("Đóng"));
  });
});
