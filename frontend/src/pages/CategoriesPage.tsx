import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Edit2, FolderTree, Plus, Trash2 } from "lucide-react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { categoriesApi } from "@/api/categories";
import { extractErrorMessage } from "@/api/client";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { DataTable, type Column } from "@/components/shared/DataTable";
import { EmptyState } from "@/components/shared/EmptyState";
import { ErrorState } from "@/components/shared/ErrorState";
import { TableSkeleton } from "@/components/shared/LoadingSkeleton";
import { PageHeader } from "@/components/shared/PageHeader";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useToast } from "@/components/shared/ToastProvider";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/hooks/useAuth";
import type { Category } from "@/types";

const categorySchema = z.object({
  name: z.string().min(1, "Category name is required.").max(100),
  description: z.string().max(1000).optional(),
  color: z.string().max(20).optional(),
});

type CategoryValues = z.infer<typeof categorySchema>;

export function CategoriesPage() {
  const { can } = useAuth();
  const canWrite = can("products:write");
  const { showSuccess, showError } = useToast();
  const queryClient = useQueryClient();

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState<Category | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Category | null>(null);

  const query = useQuery({
    queryKey: ["categories", page, search],
    queryFn: () =>
      categoriesApi.list({ page, page_size: 20, search: search || undefined }),
  });

  const form = useForm<CategoryValues>({ resolver: zodResolver(categorySchema) });

  const saveMutation = useMutation({
    mutationFn: (values: CategoryValues) =>
      editing
        ? categoriesApi.update(editing.id, values)
        : categoriesApi.create(values),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["categories"] });
      showSuccess(editing ? "Category updated." : "Category created.");
      setDialogOpen(false);
    },
    onError: (err) => showError(extractErrorMessage(err)),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => categoriesApi.remove(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["categories"] });
      showSuccess("Category deleted.");
      setDeleteTarget(null);
    },
    onError: (err) => {
      showError(extractErrorMessage(err));
      setDeleteTarget(null);
    },
  });

  const columns: Column<Category>[] = [
    {
      header: "Name",
      accessor: (c) => <span className="font-medium">{c.name}</span>,
    },
    {
      header: "Description",
      accessor: (c) => c.description || "—",
    },
    {
      header: "Status",
      accessor: (c) => <StatusBadge status={c.status} />,
    },
    ...(canWrite
      ? [
          {
            header: "Actions",
            className: "text-right",
            accessor: (c: Category) => (
              <div className="flex justify-end gap-1">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setEditing(c);
                    form.reset({
                      name: c.name,
                      description: c.description ?? "",
                      color: c.color ?? "",
                    });
                    setDialogOpen(true);
                  }}
                >
                  <Edit2 className="h-3.5 w-3.5" />
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setDeleteTarget(c)}
                >
                  <Trash2 className="h-3.5 w-3.5 text-rose-600" />
                </Button>
              </div>
            ),
          },
        ]
      : []),
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Categories"
        description="Organize your product catalog into business-scoped categories."
        actions={
          canWrite && (
            <Button
              type="button"
              onClick={() => {
                setEditing(null);
                form.reset({ name: "", description: "", color: "" });
                setDialogOpen(true);
              }}
            >
              <Plus className="h-4 w-4" />
              Add Category
            </Button>
          )
        }
      />

      <Input
        placeholder="Search categories..."
        value={search}
        onChange={(e) => {
          setSearch(e.target.value);
          setPage(1);
        }}
        className="max-w-sm"
      />

      {query.isLoading ? (
        <TableSkeleton />
      ) : query.isError ? (
        <ErrorState
          message={extractErrorMessage(query.error)}
          onRetry={() => query.refetch()}
        />
      ) : !query.data?.items.length ? (
        <EmptyState
          icon={FolderTree}
          title="No categories yet"
          description="Create a category to classify your products."
        />
      ) : (
        <DataTable
          columns={columns}
          data={query.data.items}
          keyExtractor={(c) => c.id}
          page={query.data.page}
          totalPages={query.data.total_pages}
          total={query.data.total}
          onPageChange={setPage}
        />
      )}

      <Dialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        title={editing ? "Edit Category" : "Create Category"}
      >
        <form
          onSubmit={form.handleSubmit((v) => saveMutation.mutate(v))}
          className="space-y-4"
        >
          <div className="space-y-1.5">
            <Label htmlFor="cat_name">Name</Label>
            <Input id="cat_name" {...form.register("name")} />
            {form.formState.errors.name && (
              <p className="text-xs text-rose-600">
                {form.formState.errors.name.message}
              </p>
            )}
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="cat_desc">Description</Label>
            <Input id="cat_desc" {...form.register("description")} />
          </div>
          <div className="flex justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setDialogOpen(false)}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={saveMutation.isPending}>
              {saveMutation.isPending ? "Saving..." : "Save"}
            </Button>
          </div>
        </form>
      </Dialog>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        onConfirm={() => deleteTarget && deleteMutation.mutate(deleteTarget.id)}
        title="Delete Category"
        description={`Delete "${deleteTarget?.name}"? Categories referenced by products cannot be deleted.`}
        confirmLabel="Delete"
        destructive
        loading={deleteMutation.isPending}
      />
    </div>
  );
}
