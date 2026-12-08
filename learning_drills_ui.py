"""Interactive practical exercises; private answers and immediate feedback."""
import secrets
import discord
from discord import app_commands
from design import TEAL,GOLD,validate_embed
from learning_drills import DRILLS,exercise,record,progress

def register(group,store,embed,respond,participate):
    none=discord.AllowedMentions.none()
    class DrillModal(discord.ui.Modal):
        def __init__(self,uid,kind,variant):
            super().__init__(title=DRILLS[kind][:45],timeout=300)
            self.uid,self.kind,self.variant=uid,kind,variant
            self.used=False
            for label in exercise(kind,variant)[1]:
                self.add_item(discord.ui.TextInput(label=label,max_length=40))
        async def on_submit(self,i):
            if self.used or i.user.id!=self.uid or not participate(i):return await respond(i,'Úloha není dostupná.')
            self.used=True
            try:result,explanation=record(store,self.uid,self.kind,self.variant,[str(c.value) for c in self.children])
            except ValueError as exc:return await respond(i,str(exc))
            ok=all(x[1] for x in result)
            e=embed('Správně' if ok else 'Výsledek a oprava',explanation,TEAL if ok else GOLD,'LEARNING / PRACTICE')
            for label,valid,expected in result:
                e.add_field(name=label,value='Správně' if valid else 'Správná hodnota: `'+expected+'`',inline=False)
            await i.response.send_message(embed=validate_embed(e),view=DrillView(self.uid,self.kind,finished=True),ephemeral=True,allowed_mentions=none)
    class DrillView(discord.ui.View):
        def __init__(self,uid,kind,finished=False):
            super().__init__(timeout=300)
            self.uid,self.kind,self.variant=uid,kind,secrets.randbelow(192)
            b=discord.ui.Button(label='Nová varianta' if finished else 'Zadat výsledek',style=discord.ButtonStyle.primary)
            async def clicked(i):
                if i.user.id!=self.uid or not participate(i):return await respond(i,'Úloha není dostupná.')
                if finished:
                    v=DrillView(uid,kind)
                    await i.response.edit_message(embed=v.card(),view=v,allowed_mentions=none)
                else:await i.response.send_modal(DrillModal(uid,kind,self.variant))
            b.callback=clicked;self.add_item(b)
        def card(self):
            return validate_embed(embed(DRILLS[self.kind],exercise(self.kind,self.variant)[0],TEAL,'LEARNING / PRACTICE'))
    async def open_drills(i):
        if not participate(i):return await respond(i,'Procvičování není dostupné.')
        uid=i.user.id
        stats=progress(store,uid)
        e=embed('Praktický trénink','Počítej, analyzuj a ověřuj. Každá úloha má proměnlivé zadání a okamžité vyhodnocení. Výsledky jsou soukromé a nepřidávají soutěžní body.',TEAL,'LEARNING / PRACTICE')
        v=discord.ui.View(timeout=300)
        pick=discord.ui.Select(placeholder='Vyber praktickou úlohu',options=[discord.SelectOption(label=label,value=k,description=f"{stats[k]['completed']}/{stats[k]['attempts']} úspěšných pokusů" if k in stats else 'Začni první variantou') for k,label in DRILLS.items()])
        async def chosen(j):
            if j.user.id!=uid or not participate(j):return await respond(j,'Procvičování není dostupné.')
            dv=DrillView(uid,pick.values[0])
            await j.response.edit_message(embed=dv.card(),view=dv,allowed_mentions=none)
        pick.callback=chosen;v.add_item(pick)
        await i.response.send_message(embed=validate_embed(e),view=v,ephemeral=True,allowed_mentions=none)
    @group.command(name='trenink',description='Praktické proměnlivé úlohy s automatickou kontrolou výsledků')
    async def drills(i:discord.Interaction):await open_drills(i)
    return open_drills
