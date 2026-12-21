from .visibility import filter_visible


class HiddenFilterMixin:
    """
    Mixin que filtra automaticamente objetos pelo hidden mode.

    Delegates to core.visibility.filter_visible — the single enforcement
    path for hidden-mode semantics:
    - Superusers com ?hidden=true: veem APENAS conteúdo efetivamente hidden
      (flag própria OU de qualquer ancestral na cadeia
      Episode -> Season -> Media -> Content)
    - Superusers sem ?hidden=true: veem APENAS conteúdo totalmente público
    - Usuários normais e não autenticados: SEMPRE apenas conteúdo público
    """

    def filter_queryset_by_hidden(self, queryset):
        """Aplica o filtro de hidden via core.visibility.filter_visible."""
        return filter_visible(queryset, self.request)

    def get_queryset(self):
        """Override padrão para aplicar o filtro de hidden."""
        queryset = super().get_queryset()
        return self.filter_queryset_by_hidden(queryset)
