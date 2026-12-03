<template>
  <div class="wf-panel">
    <div class="learning-hero">
      <div class="learning-hero__icon">
        <UIcon name="terminal" />
      </div>
      <div class="learning-hero__content">
        <h3 class="learning-hero__title">uCode user guide</h3>
        <p class="learning-hero__desc">
          Start with simple BASIC commands, then explore graphics and physical computing.
        </p>
        <div class="learning-hero__actions">
          <button v-if="manualIntro" class="usx-btn usx-btn--primary learning-hero__btn" @click="emit('open', manualIntro)">
            User Guide Overview
          </button>
          <button v-if="firstChapter" class="usx-btn usx-btn--secondary learning-hero__btn learning-hero__btn--secondary" @click="emit('open', firstChapter)">
            Part 1: First Steps
          </button>
        </div>
      </div>
    </div>

    <div class="wf-toolbar">
      <span class="wf-toolbar__count">
        <UIcon name="school" />
        Chapters
      </span>
      <span class="wf-toolbar__count">{{ courses.length }} modules</span>
    </div>

    <div v-if="loading" class="wf-loading">
      <UIcon name="sync" /> Loading courses...
    </div>

    <div v-else-if="courses.length === 0" class="wf-empty">
      No guide chapters are available yet.
    </div>

    <div v-else class="learning-grid">
      <div
        v-for="course in sortedCourses"
        :key="course.path"
        class="learning-card"
        :aria-current="activePath === course.path || activePath?.startsWith(course.path + '/') ? 'page' : undefined"
        role="button"
        tabindex="0"
        @click="emit('open', course)"
        @keydown.enter="emit('open', course)"
      >
        <div class="learning-card__icon">
          <UIcon :name="levelIcon(course.level)" />
        </div>
        <div class="learning-card__body">
          <span class="learning-card__title">{{
            course.title || course.name
          }}</span>

          <div class="learning-card__pills">
            <span class="task-pill task-pill--board">{{
              course.level || "all"
            }}</span>
            <span v-if="course.category" class="task-pill task-pill--tag">{{
              course.category
            }}</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from "vue";
import UIcon from "../../../skills/atoms/UIcon.vue";

interface Course {
  title?: string;
  name: string;
  path: string;
  source?: string;
  level: string;
  relevance: number;
  category?: string;
}

defineProps<{ activePath?: string }>();
const emit = defineEmits<{ (e: "open", course: Course): void; (e: "catalog", courses: Course[]): void }>();

const courses = ref<Course[]>([]);
const loading = ref(true);

const manualIntro = computed(() =>
  courses.value.find((c) => c.source === "manual" && c.path.includes("README")),
);

const firstChapter = computed(() =>
  courses.value.find(
    (c) => c.source === "manual" && c.path.includes("01-first-steps"),
  ),
);

const sortedCourses = computed(() => {
  return [...courses.value].sort((a, b) => {
    const aManual = a.source === "manual";
    const bManual = b.source === "manual";
    if (aManual && !bManual) return -1;
    if (!aManual && bManual) return 1;
    if (aManual && bManual) {
      if (a.path.includes("README")) return -1;
      if (b.path.includes("README")) return 1;
      return a.path.localeCompare(b.path);
    }
    return (b.relevance || 0) - (a.relevance || 0);
  });
});

function levelIcon(level: string): string {
  if (level === "advanced") return "stars";
  if (level === "average") return "trending_up";
  return "school";
}

async function loadCourses() {
  loading.value = true;
  try {
    const res = await fetch(`/api/docs/courses`);
    if (res.ok) {
      const data = await res.json();
      courses.value = (data.courses || data || []).filter((course: Course) => ["manual", "sonic", "learning"].includes(course.source || "learning"));
      emit("catalog", sortedCourses.value);
    }
  } catch {
    courses.value = [];
  } finally {
    loading.value = false;
  }
}

onMounted(loadCourses);
</script>

<style scoped>
.wf-panel {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-md);
}

.learning-hero {
  display: flex;
  gap: var(--usx-spacing-md);
  padding: var(--usx-spacing-md);
  background: var(--usx-color-surface-variant);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  align-items: flex-start;
}

.learning-hero__icon {
  font-size: var(--usx-icon-size-xl);
  color: var(--usx-color-primary);
  flex-shrink: 0;
}

.learning-hero__content {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-xs);
}

.learning-hero__title {
  margin: 0;
  font-size: var(--usx-font-size-base);
  font-weight: var(--usx-font-weight-semibold);
}

.learning-hero__desc {
  margin: 0;
  font-family: var(--usx-font-family-reading, var(--usx-font-family-serif));
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
  line-height: var(--usx-line-height-relaxed);
}

.learning-hero__actions {
  display: flex;
  gap: var(--usx-spacing-sm);
  margin-top: var(--usx-spacing-xs);
}

.learning-hero__btn {
  display: inline-flex;
  align-items: center;
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  border-radius: var(--usx-radius-sm);
  border: var(--usx-border-width) solid var(--usx-color-primary);
  background: var(--usx-color-primary);
  color: var(--usx-color-on-primary, var(--usx-color-on-surface));
  font-size: var(--usx-font-size-xs);
  font-weight: var(--usx-font-weight-medium);
  cursor: pointer;
  transition: opacity var(--usx-transition-fast);
}

.learning-hero__btn:hover {
  opacity: 0.9;
}

.learning-hero__btn--secondary {
  background: transparent;
  color: var(--usx-color-primary);
}

.wf-loading,
.wf-empty {
  padding: var(--usx-spacing-md);
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-sm);
  text-align: left;
}

.learning-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(28ch, 1fr));
  gap: var(--usx-spacing-sm);
}

.learning-card {
  display: flex;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-md);
  background: var(--usx-color-surface);
  border-radius: var(--usx-radius-md);
  border: var(--usx-border-width) solid var(--usx-color-border);
  cursor: pointer;
  min-height: var(--usx-touch-min);
  align-items: flex-start;
  transition:
    border-color var(--usx-transition-fast),
    transform var(--usx-transition-fast);
}

.learning-card:hover,
.learning-card:focus-visible {
  border-color: var(--usx-color-primary);
  transform: translateY(calc(var(--usx-spacing-2) * -1));
}

.learning-card__icon {
  flex-shrink: 0;
  color: var(--usx-color-primary);
}

.learning-card__body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-xs);
}

.learning-card__title {
  font-weight: var(--usx-font-weight-semibold);
  font-size: var(--usx-font-size-sm);
}

.learning-card__path {
  font-family: var(--usx-font-family-mono);
  font-size: var(--usx-font-size-xs);
  color: var(--usx-color-on-surface-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.learning-card__pills {
  display: flex;
  gap: var(--usx-spacing-xs);
  flex-wrap: wrap;
}

.task-pill {
  display: inline-flex;
  align-items: center;
  padding: 1px var(--usx-spacing-xs);
  border-radius: var(--usx-radius-sm);
  font-size: var(--usx-font-size-xs);
  font-weight: var(--usx-font-weight-medium);
  line-height: 1.4;
  white-space: nowrap;
  border: var(--usx-border-width) solid transparent;
}

.task-pill--completed {
  color: var(--usx-color-success);
  background: color-mix(in srgb, var(--usx-color-success) 10%, transparent);
}
.task-pill--review {
  color: var(--usx-color-warning);
  background: color-mix(in srgb, var(--usx-color-warning) 10%, transparent);
}
.task-pill--blocked {
  color: var(--usx-color-danger);
  background: color-mix(in srgb, var(--usx-color-danger) 8%, transparent);
}
.task-pill--board {
  color: var(--usx-color-on-surface-muted);
  background: var(--usx-color-surface-variant);
}
.task-pill--tag {
  color: var(--usx-color-info);
  background: color-mix(in srgb, var(--usx-color-info) 8%, transparent);
}
</style>

<style scoped>
.learning-card, .learning-card__body, .learning-hero { text-align: left; font-family: var(--usx-font-family-sans); }
.learning-card[aria-current="page"] { border-color: var(--usx-color-primary); background: var(--usx-color-surface-hover); }
</style>
