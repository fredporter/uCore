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
const tree = {vaults:[
  {id:'personal',source:'vault',items:[]},
  {id:'shared',source:'shared',items:[]},
  {id:'public',source:'public',items:[{name:'uDOS Documentation',path:'',source:'public',is_dir:true,children:[
    {name:'uCore',path:'',source:'ucore-docs',is_dir:true,children:[
      {name:'Guides',path:'Guides',source:'ucore-docs',is_dir:true,children:[
        {name:'GUIDE.md',path:'Guides/GUIDE.md',source:'ucore-docs',is_dir:false},
      ]},
    ]},
  ]}]},
]};
beforeEach(() => {
  vi.stubGlobal('localStorage', {getItem:()=>null,setItem:vi.fn(),removeItem:vi.fn()});
  vi.stubGlobal('fetch',vi.fn(async (url: string) => {
    if (url.includes('/api/docs/wiki/tree')) return {ok:true,json:async()=>tree};
    if (url.includes('/courses')) return {ok:true,json:async()=>({courses:chapters})};
    if (url.includes('GUIDE.md')) return {ok:true,json:async()=>({title:'Guide',content:'# Guide\n\nBody'})};
    return {ok:true,json:async()=>({title:url.includes('02.md')?'Two':'One',content:'---\ntags: [BASIC]\n---\n# Chapter\nBody'})};
  }));
});
async function setup(tab='learning', extra='') {
  const pinia=createPinia();
  const router=createRouter({history:createMemoryHistory(), routes:[{path:'/documentation',component:DocumentationSurface}]});
  await router.push(`/documentation?tab=${tab}${extra}`); await router.isReady();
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

  it('gives the Documentation tab a sidebar nav and opens documents in place',async()=>{
    const {wrapper}=await setup('udos');
    await flushPromises();
    const sidebar = wrapper.get('aside[aria-label="Documentation navigation"]');
    expect(sidebar.text()).toContain('Documentation overview');
    expect(sidebar.text()).toContain('uCore');
    expect(sidebar.text()).toContain('GUIDE.md');
    expect(wrapper.text()).toContain('Work in uDos');
    await wrapper.get('.docs-nav__link').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('Guide');
    expect(vi.mocked(fetch).mock.calls.some(([url]) => String(url).includes('/api/docs/content?source=ucore-docs&path=Guides%2FGUIDE.md'))).toBe(true);
    wrapper.unmount();
  });

  it('restores a documentation deep link',async()=>{
    const {wrapper}=await setup('udos','&source=ucore-docs&path=Guides%2FGUIDE.md');
    await flushPromises();
    expect(wrapper.text()).toContain('Guide');
    expect(wrapper.get('.docs-nav__link--active').text()).toContain('GUIDE.md');
    wrapper.unmount();
  });

  it('keeps recipe access in uEngineering and renders the embedded gallery without uCore chrome',async()=>{
    const router=createRouter({history:createMemoryHistory(), routes:[{path:'/engineering',component:EngineeringSurface}]});
    await router.push('/engineering');
    const wrapper=mount(EngineeringSurface,{global:{plugins:[createPinia(),router]}});
    await flushPromises();
    expect(wrapper.text()).toContain('Developer tools');
    const engineeringCard = wrapper.get('.doc-tool-card.usx-prose');
    expect(engineeringCard.findAll('a.usx-btn')).toHaveLength(1);
    expect(engineeringCard.get('a.usx-btn').text()).toContain('uEngineering');
    expect(wrapper.get('nav[aria-label="Engineering"]').findAll('a')).toHaveLength(1);
    expect(vi.mocked(fetch).mock.calls.some(([url]) => String(url).includes('/api/engineering/kanban'))).toBe(false);

    await router.push('/engineering?section=grid-recipes&embed=uengineering');
    await flushPromises();
    await vi.dynamicImportSettled();
    await flushPromises();
    expect(wrapper.find('nav[aria-label="Engineering"]').exists()).toBe(false);
    expect(wrapper.text()).toContain('Recipe Gallery gridcore');
    wrapper.unmount();
  });
});
