// @vitest-environment jsdom
import { mount, flushPromises } from '@vue/test-utils';
import { describe, expect, it, vi } from 'vitest';
import DocumentArticle from './DocumentArticle.vue';
vi.mock('../../utils/diagramHydrator', () => ({ hydrateDiagrams: vi.fn() }));

describe('DocumentArticle', () => {
  it('shows safe metadata pills, contents and local document navigation', async () => {
    const wrapper = mount(DocumentArticle, {props:{content:'---\ntitle: Guide\ntags: [BASIC, learning]\n---\n# Start\n## Next\n### Details\n[Chapter](next.md)\n[Reference](https://example.com)'}});
    await flushPromises();
    expect(wrapper.get('[aria-label="Document properties"]').text()).toContain('BASIC');
    expect(wrapper.get('[aria-label="Document properties"]').classes()).toContain('usx-frontmatter-card');
    expect(wrapper.find('.document-renderer__prose').classes()).toContain('usx-prose');
    expect(wrapper.get('.wiki-citation').attributes('data-source')).toBe('web');
    expect(wrapper.get('.wiki-citation').text()).toContain('Source: example.com');
    expect(wrapper.find('.document-renderer__prose').text()).not.toContain('tags:');
    // Open the Contents details to access the nav
    await wrapper.get('.reading-contents summary').trigger('click');
    expect(wrapper.find('[aria-label="Document contents"]').text()).toContain('Next');
    expect(wrapper.find('a[href="https://example.com"]').exists()).toBe(false);
    await wrapper.get('a[href="next.md"]').trigger('click');
    expect(wrapper.emitted('navigate')).toEqual([['next.md']]);
    wrapper.unmount();
  });
});
