<template>
  <div>
    <div class="usx-flex-between usx-mb-md">
      <h3 class="surface__panel-title">Contacts</h3>
      <UButton variant="secondary" size="sm" icon="refresh" @click="refresh">
        Refresh
      </UButton>
    </div>
    <p class="server-muted-text">
      Apple Contacts stay authoritative. These actions work on the uCore mirror and
      every one writes a receipt.
    </p>

    <p v-if="srv.contactNotice" class="server-muted-text">{{ srv.contactNotice }}</p>
    <p v-if="srv.contactError" class="server-muted-text">{{ srv.contactError }}</p>

    <section class="usx-mb-md">
      <h4 class="surface__panel-title">
        Duplicates · {{ srv.contactStrong }} strong, {{ srv.contactWeak }} title-only
      </h4>
      <div v-if="srv.contactDuplicates.length === 0" class="server-muted-text">
        No duplicate proposals.
      </div>
      <div v-else class="server-table-wrap">
        <table class="server-table">
          <thead>
            <tr>
              <th>Keep</th>
              <th>Merge away</th>
              <th>Evidence</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="pair in srv.contactDuplicates" :key="pair.left + pair.right">
              <td>{{ short(pair.left) }}</td>
              <td>{{ short(pair.right) }}</td>
              <td>
                <UBadge :type="pair.reason === 'email' || pair.reason === 'phone' ? 'success' : 'neutral'" size="sm">
                  {{ pair.reason }}
                </UBadge>
              </td>
              <td>
                <UButton
                  variant="secondary"
                  size="sm"
                  :disabled="srv.contactBusy || !isStrong(pair)"
                  @click="srv.mergeContacts(pair.left, pair.right)"
                >
                  Merge
                </UButton>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="usx-mb-md">
      <h4 class="surface__panel-title">Search</h4>
      <div class="usx-flex-between usx-mb-sm">
        <input
          v-model="query"
          class="usx-input"
          type="search"
          placeholder="Name, email, phone, company or note"
          @keyup.enter="runSearch"
        />
        <UButton variant="secondary" size="sm" icon="search" :disabled="srv.contactBusy" @click="runSearch">
          Search
        </UButton>
      </div>
      <div v-if="srv.contactResults.length === 0" class="server-muted-text">
        No matches yet.
      </div>
      <div v-else class="server-table-wrap">
        <table class="server-table">
          <thead>
            <tr>
              <th>Contact</th>
              <th>Details</th>
              <th>Links</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="contact in srv.contactResults" :key="contact.id">
              <td>
                {{ contact.title }}
                <span v-if="contact.company" class="server-muted-text"> · {{ contact.company }}</span>
              </td>
              <td class="server-muted-text">
                {{ [...contact.emails, ...contact.phones].join(", ") || "—" }}
              </td>
              <td class="server-muted-text">
                {{ contact.links.map((link) => `${link.kind}:${link.target}`).join(", ") || "—" }}
              </td>
              <td>
                <UButton variant="tertiary" size="sm" icon="link" :disabled="srv.contactBusy" @click="link(contact.id)">
                  Link
                </UButton>
                <UButton variant="tertiary" size="sm" icon="manage_search" :disabled="srv.contactBusy" @click="srv.indexContact(contact.id)">
                  Index
                </UButton>
                <UButton variant="tertiary" size="sm" icon="delete" :disabled="srv.contactBusy" @click="remove([contact.id])">
                  Delete
                </UButton>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section>
      <h4 class="surface__panel-title">Bulk delete</h4>
      <p class="server-muted-text">
        Deletes the uCore mirror records only. Each record is archived with a sha256
        before removal, and Apple Contacts is not touched.
      </p>
      <UButton
        variant="danger"
        size="sm"
        icon="delete_sweep"
        :disabled="srv.contactBusy || srv.contactResults.length === 0"
        @click="remove(srv.contactResults.map((contact) => contact.id))"
      >
        Delete {{ srv.contactResults.length }} search result(s)
      </UButton>
    </section>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { useSnackbarOpsStore } from '../../../stores/snackbarOps';

const srv = useSnackbarOpsStore();
const query = ref('');

function short(id: string): string {
  return id.length > 10 ? `${id.slice(0, 8)}…` : id;
}

function isStrong(pair: { reason: string }): boolean {
  return pair.reason === 'email' || pair.reason === 'phone';
}

async function refresh(): Promise<void> {
  await Promise.all([srv.fetchContactDuplicates(), runSearch()]);
}

async function runSearch(): Promise<void> {
  await srv.searchContacts(query.value);
}

async function link(id: string): Promise<void> {
  const target = window.prompt('Link target (binder, activity, document or task id)');
  if (!target) return;
  await srv.linkContact(id, 'binder', target);
}

async function remove(ids: string[]): Promise<void> {
  if (!ids.length) return;
  if (!window.confirm(`Delete ${ids.length} uCore contact mirror record(s)? They are archived first.`)) return;
  await srv.bulkDeleteContacts(ids);
}

onMounted(refresh);
</script>
