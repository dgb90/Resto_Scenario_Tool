// Usage: node eval/make_places.js saved_and_savoured.html eval
const fs=require('fs'),path=require('path');
const src=fs.readFileSync(process.argv[2],'utf8');
const t=src.indexOf('const TAGS'),te=src.indexOf('`;',t);
const TAGS=new Function(src.slice(t,te+2)+'\nreturn TAGS;')();
const esc=v=>'"'+String(v).replace(/"/g,'""')+'"';
const seen=new Set(),rows=[];
TAGS.trim().split("\n").forEach(line=>{const i=line.indexOf(":");const [cat,cui]=line.slice(0,i).split("|");
 line.slice(i+1).split(";").map(s=>s.trim().replace(/\*$/,'')).filter(Boolean).forEach(n=>{if(seen.has(n.toLowerCase()))return;seen.add(n.toLowerCase());rows.push([cat,cui||"",n]);});});
rows.sort((a,b)=>a[0].localeCompare(b[0])||a[1].localeCompare(b[1])||a[2].localeCompare(b[2]));
fs.writeFileSync(path.join(process.argv[3],'places.csv'),"category,cuisine,name\n"+rows.map(r=>r.map(esc).join(",")).join("\n")+"\n");
console.log(rows.length,"places");
