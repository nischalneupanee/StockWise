import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { Plus, Search, Shield, Edit2, UserCheck, UserX } from "lucide-react";
import { employeesApi } from "@/api/employees";
import type { Employee, RoleName } from "@/types";
import { useAuth } from "@/hooks/useAuth";
import { PageHeader } from "@/components/shared/PageHeader";
import { DataTable, type Column } from "@/components/shared/DataTable";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { DateDisplay } from "@/components/shared/DateDisplay";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { TableSkeleton } from "@/components/shared/LoadingSkeleton";
import { ErrorState } from "@/components/shared/ErrorState";
import { EmptyState } from "@/components/shared/EmptyState";
import { useToast } from "@/components/shared/ToastProvider";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Dialog } from "@/components/ui/dialog";
import { extractErrorMessage } from "@/api/client";

const createEmployeeSchema = z.object({
  full_name: z.string().trim().min(2, "Full name is required"),
  email: z.string().trim().email("Valid email is required"),
  phone: z.string().trim().optional(),
  role: z.enum(["admin", "manager", "staff"]),
  password: z.string().min(8, "Password must be at least 8 characters"),
});

const editEmployeeSchema = z.object({
  full_name: z.string().trim().min(2, "Full name is required"),
  phone: z.string().trim().optional(),
  role: z.enum(["admin", "manager", "staff"]),
});

type CreateEmployeeValues = z.infer<typeof createEmployeeSchema>;
type EditEmployeeValues = z.infer<typeof editEmployeeSchema>;

export function EmployeesPage() {
  const { user } = useAuth();
  const { showSuccess, showError } = useToast();
  const queryClient = useQueryClient();

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("");

  const [createOpen, setCreateOpen] = useState(false);
  const [editing, setEditing] = useState<Employee | null>(null);
  const [statusTarget, setStatusTarget] = useState<Employee | null>(null);

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["employees", { page, search, roleFilter, statusFilter }],
    queryFn: () =>
      employeesApi.list({
        page,
        page_size: 20,
        search: search || undefined,
        role: (roleFilter as RoleName) || undefined,
        is_active:
          statusFilter === "" ? undefined : statusFilter === "active",
      }),
  });

  const createForm = useForm<CreateEmployeeValues>({
    resolver: zodResolver(createEmployeeSchema),
    defaultValues: {
      full_name: "",
      email: "",
      phone: "",
      role: "staff",
      password: "",
    },
  });

  const editForm = useForm<EditEmployeeValues>({
    resolver: zodResolver(editEmployeeSchema),
  });

  const createMutation = useMutation({
    mutationFn: (values: CreateEmployeeValues) =>
      employeesApi.create({
        full_name: values.full_name,
        email: values.email,
        password: values.password,
        role: values.role,
        phone: values.phone || undefined,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["employees"] });
      showSuccess("The new employee account is now active.");
      createForm.reset();
      setCreateOpen(false);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const editMutation = useMutation({
    mutationFn: (values: EditEmployeeValues) => {
      if (!editing) throw new Error("No employee selected");
      return employeesApi.update(editing.id, {
        full_name: values.full_name,
        phone: values.phone || undefined,
        role: values.role,
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["employees"] });
      showSuccess("Employee updated.");
      setEditing(null);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const statusMutation = useMutation({
    mutationFn: (emp: Employee) =>
      employeesApi.updateStatus(emp.id, !emp.is_active),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ["employees"] });
      showSuccess(
        updated.is_active ? "Employee activated." : "Employee deactivated.",
      );
      setStatusTarget(null);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const openEdit = (emp: Employee) => {
    setEditing(emp);
    editForm.reset({
      full_name: emp.full_name,
      phone: emp.phone ?? "",
      role: emp.role,
    });
  };

  const columns: Column<Employee>[] = [
    {
      header: "Employee",
      accessor: (emp) => (
        <div>
          <div className="flex items-center gap-1.5 font-medium text-slate-900">
            {emp.full_name}
            {emp.is_initial_admin && (
              <span className="inline-flex items-center gap-0.5 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-700">
                <Shield className="h-3 w-3" /> Owner
              </span>
            )}
          </div>
          <p className="text-xs text-slate-500">{emp.email}</p>
        </div>
      ),
    },
    {
      header: "Role",
      accessor: (emp) => <StatusBadge status={emp.role} />,
    },
    {
      header: "Phone",
      accessor: (emp) => emp.phone || "—",
    },
    {
      header: "Status",
      accessor: (emp) => (
        <StatusBadge status={emp.is_active ? "active" : "inactive"} />
      ),
    },
    {
      header: "Last Login",
      accessor: (emp) =>
        emp.last_login_at ? (
          <DateDisplay value={emp.last_login_at} includeTime />
        ) : (
          <span className="text-slate-400">Never</span>
        ),
    },
    {
      header: "",
      className: "text-right",
      accessor: (emp) => {
        const isSelf = emp.id === user?.id;
        const protectedOwner = emp.is_initial_admin;
        return (
          <div className="flex justify-end gap-1">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => openEdit(emp)}
              title="Edit employee"
            >
              <Edit2 className="h-4 w-4" />
            </Button>
            <Button
              variant="ghost"
              size="sm"
              disabled={isSelf || protectedOwner}
              onClick={() => setStatusTarget(emp)}
              title={
                protectedOwner
                  ? "Initial administrator cannot be deactivated"
                  : isSelf
                    ? "You cannot deactivate your own account"
                    : emp.is_active
                      ? "Deactivate employee"
                      : "Activate employee"
              }
            >
              {emp.is_active ? (
                <UserX className="h-4 w-4 text-rose-600" />
              ) : (
                <UserCheck className="h-4 w-4 text-emerald-600" />
              )}
            </Button>
          </div>
        );
      },
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Employees & Roles"
        description="Manage employee accounts, role assignments, and access status."
        actions={
          <Button onClick={() => setCreateOpen(true)}>
            <Plus className="mr-1.5 h-4 w-4" />
            Add Employee
          </Button>
        }
      />

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <Input
            placeholder="Search by name or email..."
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            className="pl-9"
          />
        </div>
        <Select
          value={roleFilter}
          onChange={(e) => {
            setRoleFilter(e.target.value);
            setPage(1);
          }}
          className="w-40"
        >
          <option value="">All Roles</option>
          <option value="admin">Admin</option>
          <option value="manager">Manager</option>
          <option value="staff">Staff</option>
        </Select>
        <Select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          className="w-40"
        >
          <option value="">All Statuses</option>
          <option value="active">Active</option>
          <option value="inactive">Inactive</option>
        </Select>
      </div>

      {isLoading && <TableSkeleton rows={5} />}
      {isError && (
        <ErrorState
          title="Failed to load employees"
          message={extractErrorMessage(error)}
          onRetry={() => refetch()}
        />
      )}

      {data && data.items.length === 0 && (
        <EmptyState
          title="No employees found"
          description="Add employees to grant your team access to StockWise."
        />
      )}

      {data && data.items.length > 0 && (
        <DataTable
          columns={columns}
          data={data.items}
          keyExtractor={(emp) => emp.id}
          page={data.page}
          totalPages={data.total_pages}
          total={data.total}
          onPageChange={setPage}
        />
      )}

      <Dialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Add Employee"
        description="Create a new user account for your business."
      >
        <form
          onSubmit={createForm.handleSubmit((v) => createMutation.mutate(v))}
          className="space-y-4"
        >
          <div>
            <Label htmlFor="emp-name">Full Name</Label>
            <Input id="emp-name" {...createForm.register("full_name")} />
            {createForm.formState.errors.full_name && (
              <p className="mt-1 text-xs text-rose-600">
                {createForm.formState.errors.full_name.message}
              </p>
            )}
          </div>
          <div>
            <Label htmlFor="emp-email">Email</Label>
            <Input
              id="emp-email"
              type="email"
              {...createForm.register("email")}
            />
            {createForm.formState.errors.email && (
              <p className="mt-1 text-xs text-rose-600">
                {createForm.formState.errors.email.message}
              </p>
            )}
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <Label htmlFor="emp-phone">Phone (optional)</Label>
              <Input id="emp-phone" {...createForm.register("phone")} />
            </div>
            <div>
              <Label htmlFor="emp-role">Role</Label>
              <Select id="emp-role" {...createForm.register("role")}>
                <option value="staff">Staff</option>
                <option value="manager">Manager</option>
                <option value="admin">Admin</option>
              </Select>
            </div>
          </div>
          <div>
            <Label htmlFor="emp-pass">Initial Password</Label>
            <Input
              id="emp-pass"
              type="password"
              {...createForm.register("password")}
            />
            {createForm.formState.errors.password && (
              <p className="mt-1 text-xs text-rose-600">
                {createForm.formState.errors.password.message}
              </p>
            )}
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setCreateOpen(false)}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={createMutation.isPending}>
              {createMutation.isPending ? "Creating..." : "Create Employee"}
            </Button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={Boolean(editing)}
        onClose={() => setEditing(null)}
        title="Edit Employee"
        description={editing?.email}
      >
        <form
          onSubmit={editForm.handleSubmit((v) => editMutation.mutate(v))}
          className="space-y-4"
        >
          <div>
            <Label htmlFor="edit-name">Full Name</Label>
            <Input id="edit-name" {...editForm.register("full_name")} />
            {editForm.formState.errors.full_name && (
              <p className="mt-1 text-xs text-rose-600">
                {editForm.formState.errors.full_name.message}
              </p>
            )}
          </div>
          <div>
            <Label htmlFor="edit-phone">Phone</Label>
            <Input id="edit-phone" {...editForm.register("phone")} />
          </div>
          <div>
            <Label htmlFor="edit-role">Role</Label>
            <Select
              id="edit-role"
              disabled={editing?.is_initial_admin || editing?.id === user?.id}
              {...editForm.register("role")}
            >
              <option value="staff">Staff</option>
              <option value="manager">Manager</option>
              <option value="admin">Admin</option>
            </Select>
            {(editing?.is_initial_admin || editing?.id === user?.id) && (
              <p className="mt-1 text-xs text-slate-500">
                Your own role or the initial owner role cannot be changed here.
              </p>
            )}
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setEditing(null)}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={editMutation.isPending}>
              {editMutation.isPending ? "Saving..." : "Save Changes"}
            </Button>
          </div>
        </form>
      </Dialog>

      <ConfirmDialog
        open={Boolean(statusTarget)}
        onClose={() => setStatusTarget(null)}
        title={
          statusTarget?.is_active ? "Deactivate Employee" : "Activate Employee"
        }
        description={
          statusTarget?.is_active
            ? `Deactivating ${statusTarget?.full_name} will immediately revoke their access.`
            : `Restore StockWise access for ${statusTarget?.full_name}?`
        }
        confirmLabel={statusTarget?.is_active ? "Deactivate" : "Activate"}
        destructive={Boolean(statusTarget?.is_active)}
        loading={statusMutation.isPending}
        onConfirm={() => {
          if (statusTarget) statusMutation.mutate(statusTarget);
        }}
      />
    </div>
  );
}
