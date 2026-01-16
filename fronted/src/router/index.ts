import type { RouteRecordRaw } from "vue-router";
import DefaultLayout from "@/layouts/DefaultLayout.vue";
import Cockpit from "@/views/Cockpit.vue";

const routes: RouteRecordRaw[] = [
  { path: "/", redirect: "/cockpit" },
  {
    path: "/",
    component: DefaultLayout,
    children: [
      { path: "/cockpit", component: Cockpit },
      { path: '/CityHeat', component: () => import('@/views/CityHeatAnalysis.vue'), meta: { title: '城市景点' } },
      // { path: '/SightManager', component: () => import('@/views/SightManager.vue'), meta: { title: '城市景点' } },
      // { path: "/CommentManager", component: () => import("@/views/CommentManager.vue"), meta: { title: "景点管理" } },
      // { path: "/ScienceAna", component: () => import("@/views/ScienceAna.vue"), meta: { title: "数据分析" } },
      // { path: "/SystemManager", component: () => import("@/views/SystemManager.vue"), meta: { title: "系统管理" } },

]
  }
];
export default routes;
