// @vitest-environment jsdom
import { mount, flushPromises } from '@vue/test-utils';
import { createPinia } from 'pinia';
import { createMemoryHistory, createRouter } from 'vue-router';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import DocumentationSurface from './DocumentationSurface.vue';
import EngineeringSurface from '../engineering/EngineeringSurface.vue';
vi.mock('../../utils/diagramHydrator', () => ({hydrateDiagrams: vi.fn()}));
vi.mock('./LocalWikiReader.vue', () => ({default: {template:'<div>Knowledge library</div>'}}));
vi.mock('../recipes/RecipeGallerySurface.vue', () => ({default: {props:['lane'],template:'<h1>Recipe Gallery {{ lane }}</h1>'}}));
const chapters = [{name:'One',path:'01.md',source:'manual',level:'basic'}, {name:'Two',path:'02.md',source:'manual',level:'basic'}];
beforeEach(() => {
  vi.stubGlobal('localStorage', {getItem:()=>null,setItem:vi.fn(),removeItem:vi.fn()});
  vi.stubGlobal('fetch',vi.fn(async (url: string) => ({ok:true,json:async()=>url.includes('/courses') ? {courses:chapters} : {title:url.includes('02.md')?'Two':'One',content:'---\ntags: [BASIC]\n---\n# Chapter\nBody'}})));
});
async function setup(tab='learning') {
  const pinia=createPinia();
  const router=createRouter({history:createMemoryHistory(), routes:[{path:'/documentation',component:DocumentationSurface}]});
  await router.push(`/documentation?tab=${tab}`); await router.isReady();
  const wrapper=mount(DocumentationSurface,{attachTo:document.body,global:{plugins:[pinia,router]}});
  await flushPromises(); return {wrapper,pinia,router};
}
describe('documentation navigation',()=>{
  it('keeps chapter context when entering and exiting full-screen',async()=>{
    const {wrapper}=await setup();
    await wrapper.findAll('.learning-card')[0].trigger('click'); await flushPromises();
    expect(wrapper.get('[aria-label="Reading location"]').text()).toContain('1 of 2');
    expect(wrapper.get('[aria-label="Document properties"]').text()).toContain('BASIC');
    await wrapper.get('[aria-label="Full screen"]').trigger('click'); await flushPromises();
    expect(wrapper.find('.doc-sidepanel--fullscreen').exists()).toBe(true);
    await wrapper.get('[aria-label="Next document"]').trigger('click'); await flushPromises();
    expect(wrapper.get('[aria-label="Reading location"]').text()).toContain('2 of 2');
    expect(wrapper.get('[aria-label="Next document"]').attributes('disabled')).toBeDefined();
    document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'})); await flushPromises();
    expect(wrapper.find('.doc-sidepanel--fullscreen').exists()).toBe(false);
    expect(wrapper.find('[aria-label="Reading view"]').exists()).toBe(true);
    await wrapper.get('[aria-label="Return to library"]').trigger('click'); await flushPromises();
    expect(wrapper.find('[aria-label="Reading view"]').exists()).toBe(false);
    wrapper.unmount();
  });
  it('keeps Engineering out of the Knowledge library',async()=>{
    const {wrapper}=await setup('wiki');
    expect(wrapper.text()).toContain('Knowledge library');
    expect(wrapper.text()).not.toContain('Engineering');
    wrapper.unmount();
  });

  it('opens Recipes from the standalone Engineering surface',async()=>{
    const router=createRouter({history:createMemoryHistory(), routes:[{path:'/engineering',component:EngineeringSurface}]});
    await router.push('/engineering');
    const wrapper=mount(EngineeringSurface,{global:{plugins:[createPinia(),router]}});
    await flushPromises();
    expect(wrapper.text()).toContain('Developer tools');
    const roadmap = wrapper.findAll('button').find(button => button.text().includes('Roadmap in Safari'))!;
    vi.mocked(fetch).mockClear();
    vi.mocked(fetch).mockResolvedValueOnce(Response.json({ success: true, message: 'Kanban opened in Safari.' }));
    await roadmap.trigger('click');
    await flushPromises();
    expect(fetch).toHaveBeenCalledWith('/api/engineering/kanban/open/ucode', expect.objectContaining({ method: 'POST' }));
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(wrapper.text()).toContain('Kanban opened in Safari.');
    await wrapper.get('nav[aria-label="Engineering"]').findAll('a')[1].trigger('click');
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe('/engineering?section=recipes');
    await vi.dynamicImportSettled();
    await flushPromises();
    expect(wrapper.text()).toContain('Recipe Gallery usx');
    const gridTab = wrapper.get('nav[aria-label="Engineering"]').findAll('a').find(tab => tab.text().includes('Grid Recipes'))!;
    await gridTab.trigger('click');
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe('/engineering?section=grid-recipes');
    expect(wrapper.text()).toContain('Recipe Gallery gridcore');
    await router.push('/engineering?section=recipes');
    await flushPromises();
    expect(wrapper.text()).toContain('Recipe Gallery usx');
    wrapper.unmount();
  });
});
