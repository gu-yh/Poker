self.addEventListener('notificationclick',event=>{
  event.notification.close();
  event.waitUntil(self.clients.matchAll({type:'window',includeUncontrolled:true}).then(tabs=>{
    const table=tabs.find(tab=>new URL(tab.url).pathname==='/');
    return table?table.focus():self.clients.openWindow('/');
  }));
});
