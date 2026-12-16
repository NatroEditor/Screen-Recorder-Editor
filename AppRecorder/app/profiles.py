"""Named recording settings, stored locally; never touches video files."""
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog


from moment import moment_seconds

MAX_SAVES = 5

def read_profiles(path):
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or any(not isinstance(k, str) or not isinstance(v, dict) for k,v in data.items()):
        raise ValueError('Invalid settings profiles file.')
    return data


def write_profiles(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')
    temp.replace(path)


def match_window(targets, title):
    if not title:
        return None
    exact = [i for i,t in enumerate(targets) if t[2] == title]
    if len(exact) == 1:
        return exact[0]
    # Do not guess between multiple windows or switch to another window.
    return None



def create_named_save(app, path, parent):
    """Save current settings directly, without opening the profile manager."""
    try:
        snapshot = app.profile_snapshot()
        data = read_profiles(path)
        if len(data) >= MAX_SAVES:
            messagebox.showinfo('New Save', 'Maximum of five saves. Delete a save in Edit Saves first.', parent=parent)
            return None
        while True:
            name = simpledialog.askstring('New Save', 'Name your new settings save:', parent=parent)
            if name is None:
                return None
            name = name.strip()
            if not name:
                messagebox.showerror('New Save', 'Enter a name for your save.', parent=parent)
                continue
            if any(k.casefold() == name.casefold() for k in data):
                messagebox.showerror('New Save', 'A save with that name already exists.', parent=parent)
                continue
            # Re-read before writing to avoid overwriting a profile added meanwhile.
            data = read_profiles(path)
            if len(data) >= MAX_SAVES:
                messagebox.showinfo('New Save', 'Maximum of five saves.', parent=parent)
                return None
            if any(k.casefold() == name.casefold() for k in data):
                messagebox.showerror('New Save', 'A save with that name already exists.', parent=parent)
                continue
            write_profiles(path, {**data, name: snapshot})
            return name
    except (OSError, ValueError) as exc:
        messagebox.showerror('New Save', str(exc), parent=parent)
        return None

class ProfileManager(tk.Toplevel):
    def __init__(self, app, path):
        super().__init__(app.root)
        self.app, self.path = app, path
        self.title('Edit Saves — Recording settings')
        self.configure(bg='#111827'); self.geometry('650x440'); self.minsize(550,400)
        self.transient(app.root)
        self.data = read_profiles(path)
        frame = ttk.Frame(self, padding=18); frame.pack(fill='both', expand=True)
        frame.columnconfigure(0,weight=1); frame.columnconfigure(1,weight=1); frame.rowconfigure(2,weight=1)
        ttk.Label(frame,text='Saved settings',font=('Segoe UI',19,'bold')).grid(row=0,column=0,columnspan=2,sticky='w')
        ttk.Label(frame,text='Save, rename or delete recording configurations. No video files are changed.',style='Hint.TLabel',wraplength=580).grid(row=1,column=0,columnspan=2,sticky='w',pady=(3,12))
        self.list = tk.Listbox(frame,exportselection=False,bg='#1f2937',fg='white',selectbackground='#1874ce',font=('Segoe UI',11),width=24)
        self.list.grid(row=2,column=0,sticky='nsew',padx=(0,12)); self.list.bind('<<ListboxSelect>>',lambda e:self.details())
        self.info=tk.StringVar(); ttk.Label(frame,textvariable=self.info,wraplength=280,justify='left').grid(row=2,column=1,sticky='nw')
        actions=ttk.Frame(frame); actions.grid(row=3,column=0,columnspan=2,sticky='ew',pady=(12,0))
        for text,fn in [('Save',self.create),('Rename',self.rename),('Delete',self.delete)]:
            ttk.Button(actions,text=text,command=fn).pack(side='left',padx=(0,5))
        ttk.Button(actions,text='Back',command=self.destroy).pack(side='right')
        ttk.Label(frame,text='Open a named save from the main menu. Changes there save automatically.',style='Hint.TLabel',wraplength=580).grid(row=4,column=0,columnspan=2,sticky='w',pady=(8,0))
        self.refresh()
    def selected(self):
        sel=self.list.curselection(); return self.list.get(sel[0]) if sel else None
    def refresh(self, name=None):
        self.list.delete(0,'end')
        for i,k in enumerate(sorted(self.data,key=str.casefold)):
            self.list.insert('end',k)
            if k==name: self.list.selection_set(i); self.list.see(i)
        self.details()
    def details(self):
        name=self.selected()
        if not name:
            self.info.set('Select a saved configuration, or click Save to create one.'); return
        p=self.data[name]
        self.info.set(f"Application: {p.get('target') or 'Not selected'}\n\nStart / stop: {p.get('toggle') or 'Not assigned'}\nStop only: {p.get('stop') or 'Not assigned'}\n\nFrame rate: {p.get('fps')} FPS\nSave to: {p.get('folder')}\n\nSide previews: {'On' if p.get('show_saves') else 'Off'}\nSave a Moment: {str(moment_seconds(p))+' seconds' if p.get('moment_enabled') else 'Off'}")
    def commit(self,data,name=None):
        try: write_profiles(self.path,data)
        except OSError as exc: messagebox.showerror('Edit Saves',str(exc),parent=self); return
        self.data=data; self.refresh(name); self.app.refresh_save_buttons()
    def ask_name(self,initial=''):
        name=simpledialog.askstring('Save name','Name your recording settings:',initialvalue=initial,parent=self)
        if not name or not name.strip(): return None
        name=name.strip()
        if name!=initial and any(k.casefold()==name.casefold() for k in self.data):
            messagebox.showerror('Edit Saves','A save with that name already exists.',parent=self); return None
        return name
    def snapshot(self):
        try: return self.app.profile_snapshot()
        except ValueError as exc: messagebox.showerror('Edit Saves',str(exc),parent=self); return None
    def create(self):
        if len(self.data) >= MAX_SAVES:
            messagebox.showinfo('Edit Saves','Maximum of five saves. Delete one first.',parent=self); return
        p=self.snapshot()
        if p is None: return
        name=self.ask_name()
        if name: self.commit({**self.data,name:p},name)
    def update_profile(self):
        name=self.selected()
        if not name: return
        p=self.snapshot()
        if p is not None and messagebox.askyesno('Update save',f'Replace settings in "{name}"?',parent=self): self.commit({**self.data,name:{**p,'enabled':self.data[name].get('enabled',False)}},name)
    def rename(self):
        old=self.selected()
        if not old: return
        name=self.ask_name(old)
        if name and name!=old:
            data=dict(self.data); data[name]=data.pop(old); self.commit(data,name)
    def delete(self):
        name=self.selected()
        if name and messagebox.askyesno('Delete settings',f'Delete settings save "{name}"? Videos will not be deleted.',parent=self):
            data=dict(self.data); del data[name]; self.commit(data)
    def load(self):
        name=self.selected()
        if not name: return
        try: self.app.load_profile(self.data[name],name)
        except ValueError as exc: messagebox.showerror('Load settings',str(exc),parent=self); return
        self.destroy()
