import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { useCopy } from "./Lume";
import { apiClient } from "../lib/api";
import { isHiddenMode } from "../lib/hidden";

export function Journal({ hash, resume }: { hash: string; resume: number }) {
  const t = useCopy(),
    [open, set] = useState(false),
    client = useQueryClient();
  const hidden = isHiddenMode();
  const note = useQuery({
    queryKey: ["journal", hash, hidden],
    enabled: open,
    queryFn: () =>
      apiClient.get<{
        entries: { category: string; key: string; data: { text?: string } }[];
      }>("/cinema/diary/", { key: hash }),
  });
  const recap = useQuery({
    queryKey: ["recap", hash, hidden, resume],
    enabled: open && resume > 0,
    queryFn: () =>
      apiClient.get<{ items: { text: string }[] }>("/cinema/scenes/", {
        hash,
        until: Math.floor(resume),
      }),
  });
  const save = useMutation({
    mutationFn: (body: object) =>
      apiClient.post("/cinema/diary/", { ...body, hidden, key: hash }),
    onSuccess: () => {
      void client.invalidateQueries();
    },
  });
  return (
    <details className="lf-journal" onToggle={(e) => set(e.currentTarget.open)}>
      <summary>
        {t("Meu diário", "My diary")}
        {resume > 0 ? " · " + t("Onde parei?", "Where was I?") : ""}
      </summary>
      {!!recap.data?.items.length && (
        <p>
          {[...recap.data.items]
            .reverse()
            .map((x) => x.text)
            .join(" ")}
        </p>
      )}
      {resume > 0 && recap.data && !recap.data.items.length && (
        <small>
          {t("Sem falas indexadas nesse trecho.", "No indexed dialogue here.")}
        </small>
      )}
      {note.data && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const text = String(
              new FormData(e.currentTarget).get("note") || "",
            );
            save.mutate({ category: "note", text, remove: !text.trim() });
          }}
        >
          <textarea
            name="note"
            maxLength={1200}
            placeholder={t("Anotação só para você…", "Private note…")}
            defaultValue={
              note.data.entries.find(
                (e) => e.key === hash && e.category === "note",
              )?.data.text || ""
            }
          />
          <div className="lf-actions">
            <button className="jf-link" disabled={save.isPending}>
              {t("Guardar", "Save")}
            </button>
            <button
              type="button"
              className="jf-link"
              disabled={save.isPending}
              onClick={() => save.mutate({ category: "later" })}
            >
              {t("Hoje não · 12h", "Not now · 12h")}
            </button>
            <Link to="/cinema?view=diary">
              {t("Ver diário", "View diary")} ↗
            </Link>
          </div>
        </form>
      )}
      {save.isSuccess && t("Atualizado", "Updated")}
      {(save.isError || note.isError) && t("Tente novamente", "Please retry")}
    </details>
  );
}
