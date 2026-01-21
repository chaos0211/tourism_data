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
      { path: "/SightHeatDistribution", component: () => import("@/views/SightHeatDistribution.vue"), meta: { title: "景点管理" } },
      { path: "/CommentAnalysis", component: () => import("@/views/CommentAnalysis.vue"), meta: { title: "景点分析" } },
      // { path: "/SystemManager", component: () => import("@/views/SystemManager.vue"), meta: { title: "系统管理" } },

]
  }
];
export default routes;
