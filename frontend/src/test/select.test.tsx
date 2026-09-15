import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { useForm } from "react-hook-form";
import { describe, expect, it, vi } from "vitest";
import { Select } from "@/components/ui/select";

function TestSelectForm({ onSubmit }: { onSubmit: (role: string) => void }) {
  const { register, handleSubmit } = useForm<{ role: string }>({
    defaultValues: { role: "staff" },
  });
  return (
    <form onSubmit={handleSubmit((v) => onSubmit(v.role))}>
      <Select aria-label="Role" {...register("role")}>
        <option value="staff">Staff</option>
        <option value="manager">Manager</option>
        <option value="admin">Admin</option>
      </Select>
      <button type="submit">Submit</button>
    </form>
  );
}

describe("Select UI component", () => {
  it("forwards ref to react-hook-form and submits updated selection", async () => {
    const onSubmit = vi.fn();
    render(<TestSelectForm onSubmit={onSubmit} />);

    const select = screen.getByLabelText("Role") as HTMLSelectElement;
    fireEvent.change(select, { target: { value: "manager" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledWith("manager");
    });
  });
});
