package com.nova.remote;

import android.content.Context;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.io.*;
import java.net.*;
import java.security.*;
import java.util.*;
import javax.net.ssl.*;
import org.json.JSONObject;

/** Local-only TLS transport, owned by an explicitly approved MediaProjection session. */
final class LocalMirror implements AutoCloseable {
    static final int PORT=18765;
    static final String ALIAS="nova_local_tls_v3";
    static final String SECRET="local_mirror_secret";
    static final String ADDRESS="local_mirror_address";
    static final java.nio.charset.Charset UTF8=java.nio.charset.StandardCharsets.UTF_8;
    volatile boolean closed;
    volatile SSLServerSocket listener;
    volatile SSLSocket client;
    final LocalLinkService owner;
    final String address,secret;
    LocalMirror(LocalLinkService owner,String address,String secret){this.owner=owner;this.address=address;this.secret=secret;}
    static boolean privateAddress(InetAddress a){
        if(!(a instanceof Inet4Address))return false;
        byte[] b=a.getAddress();int x=b[0]&255,y=b[1]&255;
        return x==10||(x==172&&y>=16&&y<=31)||(x==192&&y==168);
    }
    static String[] addresses()throws Exception{
        ArrayList<String> out=new ArrayList<>();
        Enumeration<NetworkInterface> ns=NetworkInterface.getNetworkInterfaces();
        while(ns!=null&&ns.hasMoreElements()){
            NetworkInterface n=ns.nextElement();if(!n.isUp()||n.isLoopback())continue;
            for(InetAddress addr:Collections.list(n.getInetAddresses()))if(privateAddress(addr)&&!out.contains(addr.getHostAddress()))out.add(addr.getHostAddress());
        }
        return out.toArray(new String[0]);
    }
    static synchronized KeyStore keys(Context context)throws Exception{
        File file=new File(context.getFilesDir(),"nova-local-identity-v3.p12");
        String password=MainActivity.prefs(context).getString("local_identity_password","");
        if(password.isEmpty()){
            password=MainActivity.token()+MainActivity.token();
            if(!MainActivity.prefs(context).edit().putString("local_identity_password",password).commit())throw new IOException("Cannot save identity");
        }
        KeyStore ks=KeyStore.getInstance("PKCS12");
        if(file.exists()){try(InputStream in=new FileInputStream(file)){ks.load(in,password.toCharArray());}}
        else{
            ks.load(null,password.toCharArray());
            okhttp3.tls.HeldCertificate held=new okhttp3.tls.HeldCertificate.Builder().rsa2048()
                .commonName("NOVA Local Device").duration(3650,java.util.concurrent.TimeUnit.DAYS).build();
            ks.setKeyEntry(ALIAS,held.keyPair().getPrivate(),password.toCharArray(),new java.security.cert.Certificate[]{held.certificate()});
            android.util.AtomicFile atomic=new android.util.AtomicFile(file);
            FileOutputStream out=atomic.startWrite();
            try{ks.store(out,password.toCharArray());atomic.finishWrite(out);}catch(Exception e){atomic.failWrite(out);throw e;}
        }
        return ks;
    }
    static String fingerprint(Context c)throws Exception{
        byte[] digest=MessageDigest.getInstance("SHA-256").digest(keys(c).getCertificate(ALIAS).getEncoded());
        StringBuilder b=new StringBuilder();for(byte x:digest)b.append(String.format(Locale.ROOT,"%02x",x&255));return b.toString();
    }
    static String ticket(Context c,String address)throws Exception{
        if(!Arrays.asList(addresses()).contains(address))throw new IOException("Selected local address is no longer available.");
        String pin=fingerprint(c);String secret=MainActivity.prefs(c).getString(SECRET,"");
        if(!secret.matches("[a-f0-9]{32}")||!pin.equals(MainActivity.prefs(c).getString("local_tls_pin","")))secret=MainActivity.token();
        if(!MainActivity.prefs(c).edit().putString(SECRET,secret).putString(ADDRESS,address).putString("local_tls_pin",pin).commit())throw new IOException("Cannot save local pairing");
        return "NOVA1|"+address+":"+PORT+"|"+pin+"|"+secret;
    }
    void start(){new Thread(this::serve,"nova-local-tls").start();}
    boolean allowed(){return !closed&&LocalLinkService.current==owner&&owner.server==this&&LocalLinkService.notificationsVisible(owner)&&MainActivity.prefs(owner).getBoolean("local_link_enabled",false)&&secret.equals(MainActivity.prefs(owner).getString(SECRET,""));}
    void serve(){
        try{
            KeyStore ks=keys(owner);
            KeyManagerFactory km=KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm());
            km.init(ks,MainActivity.prefs(owner).getString("local_identity_password","").toCharArray());
            SSLContext tls=SSLContext.getInstance("TLS");tls.init(km.getKeyManagers(),null,new SecureRandom());
            SSLServerSocket ss=(SSLServerSocket)tls.getServerSocketFactory().createServerSocket();listener=ss;
            ss.setUseClientMode(false);ss.setNeedClientAuth(false);ss.setEnabledProtocols(new String[]{"TLSv1.2"});ss.setReuseAddress(true);
            ss.bind(new InetSocketAddress(InetAddress.getByName(address),PORT),1);ss.setSoTimeout(1000);
            owner.localStatus="Local server ready";
            while(allowed()){
                try(SSLSocket socket=(SSLSocket)ss.accept()){
                    client=socket;
                    if(!privateAddress(socket.getInetAddress()))continue;
                    socket.setSoTimeout(8000);socket.setTcpNoDelay(true);socket.setUseClientMode(false);
                    owner.localStatus="Negotiating TLS with local laptop";socket.startHandshake();
                    handle(socket);
                }catch(SocketTimeoutException ignored){}catch(Exception e){if(allowed()){owner.localStatus="Local connection: "+e.getClass().getSimpleName();android.util.Log.w("NOVA_LOCAL",owner.localStatus,e);}}
                finally{boolean hadClient=client!=null;client=null;if(hadClient&&allowed()){owner.localStatus="Waiting for saved laptop";owner.updateNotice(false);}}
            }
        }catch(Exception e){if(!closed){owner.localStatus="Local server error: "+e.getClass().getSimpleName();android.util.Log.w("NOVA_LOCAL",owner.localStatus,e);}}
        finally{close();}
    }
    static void send(DataOutputStream out,byte[] b)throws IOException{out.writeInt(b.length);out.write(b);out.flush();}
    static void json(DataOutputStream out,JSONObject j)throws Exception{send(out,j.toString().getBytes(UTF8));}
    static JSONObject read(DataInputStream in)throws Exception{
        int size=in.readInt();if(size<2||size>8192)throw new IOException("Invalid request size");
        byte[] b=new byte[size];in.readFully(b);return new JSONObject(new String(b,UTF8));
    }
    void handle(SSLSocket socket)throws Exception{
        DataInputStream in=new DataInputStream(new BufferedInputStream(socket.getInputStream()));
        DataOutputStream out=new DataOutputStream(new BufferedOutputStream(socket.getOutputStream()));
        JSONObject hello=read(in);
        if(!allowed())return;
        if(!MessageDigest.isEqual(secret.getBytes(UTF8),hello.optString("token").getBytes(UTF8))){json(out,new JSONObject().put("ok",false).put("error","Pairing ticket rejected"));return;}
        json(out,new JSONObject().put("ok",true));
        owner.localStatus="Authenticated laptop connected";owner.updateNotice(true);
        while(allowed()){
            JSONObject req=read(in);String action=req.optString("action");
            if(!allowed())return;
            if("status".equals(action)){
                json(out,new JSONObject().put("ok",true).put("model",android.os.Build.MODEL).put("deviceState",ScreenService.deviceState(owner)).put("screen",ScreenService.localActive()).put("ready",ScreenService.localActive()&&ScreenService.ready()));
            }else if("request_unlock".equals(action)){
                json(out,new JSONObject().put("ok",true).put("message",owner.requestUnlock()));
            }else if("request_screen".equals(action)){
                if(!"unlocked".equals(ScreenService.deviceState(owner))){json(out,new JSONObject().put("ok",false).put("error","Unlock phone first"));continue;}
                if(!ScreenService.localActive())owner.requestCapture();
                json(out,new JSONObject().put("ok",true).put("message",ScreenService.localActive()?"Screen already active":"Approve screen sharing on your phone"));
            }else if("frame".equals(action)){
                try{
                    if(!ScreenService.localActive()||!ScreenService.unlocked()||!ScreenService.matchingDisplay())throw new IOException(ScreenService.diagnostic());
                    byte[] frame=Base64.decode(ScreenService.frame(),Base64.DEFAULT);
                    if(!allowed())return;
                    if(!ScreenService.localActive()||!ScreenService.unlocked()){json(out,new JSONObject().put("ok",false).put("error","Unlock phone or resume screen sharing"));continue;}
                    json(out,new JSONObject().put("ok",true).put("frame",true).put("controls",ScreenService.controls&&RemoteInput.current!=null));send(out,frame);
                }catch(Exception e){json(out,new JSONObject().put("ok",false).put("deviceState",ScreenService.deviceState(owner)).put("error",ScreenService.diagnostic()));}
            }else if(Arrays.asList("tap","swipe","home","back","recents","type").contains(action)){
                try{
                    JSONObject args=req.optJSONObject("args");if(args==null)args=new JSONObject();
                    if("type".equals(action)&&args.optString("text").length()>1000)throw new IOException("Text too long");
                    if(!ScreenService.localActive()||!ScreenService.ready())throw new IOException(ScreenService.diagnostic());
                    String result=RemoteInput.perform(action,args);
                    json(out,new JSONObject().put("ok",true).put("message",result));
                }catch(Exception e){json(out,new JSONObject().put("ok",false).put("error",e.getMessage()==null?"Control rejected":e.getMessage()));}
            }else{json(out,new JSONObject().put("ok",false).put("error","Unsupported action"));}
        }
    }
    @Override public void close(){
        closed=true;try{if(client!=null)client.close();}catch(IOException ignored){}
        try{if(listener!=null)listener.close();}catch(IOException ignored){}
    }
}
